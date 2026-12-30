#!/bin/bash

# fail MSG: signal CloudFormation FAILURE and stop instead of running a broken instance
fail() { echo "ERROR: $1"; cfn-signal --exit-code 1 --stack ${AWS::StackName} --resource Asg --region ${AWS::Region}; exit 1; }
# need_keys FILE KEY...: fail unless the JSON in FILE has a value for each KEY (a failed
# fetch leaves FILE empty, and jq -r turns a missing key into "null")
need_keys() {
    local f=$1; shift
    jq -e '. as $o | all($ARGS.positional[]; (($o[.] // "") | tostring) != "")' "$f" --args "$@" >/dev/null \
        || fail "$f has no value for one of: $*"
}

# aws cloudwatch
sed -i 's/ASG_APP_LOG_GROUP_PLACEHOLDER/${AsgAppLogGroup}/g' /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json
sed -i 's/ASG_SYSTEM_LOG_GROUP_PLACEHOLDER/${AsgSystemLogGroup}/g' /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json
systemctl enable amazon-cloudwatch-agent
systemctl start amazon-cloudwatch-agent

# reprovision if access key is rotated
# access key serial: ${SesInstanceUserAccessKeySerial}

# apache
openssl req -x509 -nodes -days 3650 -newkey rsa:2048 \
  -keyout /etc/ssl/private/apache-selfsigned.key \
  -out /etc/ssl/certs/apache-selfsigned.crt \
  -subj '/CN=localhost'

mkdir -p /opt/oe/patterns

# secretsmanager
# secret.json and instance.json hold credentials: create them root-only
umask 077
SECRET_ARN="${DbSecretArn}"
echo $SECRET_ARN > /opt/oe/patterns/secret-arn.txt
SECRET_NAME=$(aws secretsmanager list-secrets --query "SecretList[?ARN=='$SECRET_ARN'].Name" --output text)
echo $SECRET_NAME > /opt/oe/patterns/secret-name.txt

aws ssm get-parameter \
    --name "/aws/reference/secretsmanager/$SECRET_NAME" \
    --with-decryption \
    --query Parameter.Value \
| jq -r . > /opt/oe/patterns/secret.json
need_keys /opt/oe/patterns/secret.json username password

DB_PASSWORD=$(cat /opt/oe/patterns/secret.json | jq -r .password)
DB_USERNAME=$(cat /opt/oe/patterns/secret.json | jq -r .username)

/root/check-secrets.py ${AWS::Region} ${InstanceSecretName} || fail "check-secrets.py could not generate the instance secrets"

aws ssm get-parameter \
    --name "/aws/reference/secretsmanager/${InstanceSecretName}" \
    --with-decryption \
    --query Parameter.Value \
| jq -r . > /opt/oe/patterns/instance.json
need_keys /opt/oe/patterns/instance.json access_key_id secret_access_key app_key

ACCESS_KEY_ID=$(cat /opt/oe/patterns/instance.json | jq -r .access_key_id)
SECRET_ACCESS_KEY=$(cat /opt/oe/patterns/instance.json | jq -r .secret_access_key)
APP_KEY=$(cat /opt/oe/patterns/instance.json | jq -r .app_key)
umask 022

# Redis endpoint lookup (exports REDIS_HOST / REDIS_PORT); replaced at synth time
# REDIS_ENDPOINT_WAIT

# .env holds the database, SES and S3 credentials and APP_KEY: write it
# root-only, then let the web user (Apache, Horizon, artisan) read it
umask 077
cat <<EOF > /usr/share/webapps/pixelfed/.env
APP_NAME="${AppName}"
APP_ENV="production"
APP_KEY="$APP_KEY"
APP_DEBUG="false"

# Instance Configuration
OPEN_REGISTRATION="true"
ENFORCE_EMAIL_VERIFICATION="true"
PF_MAX_USERS="1000000"
OAUTH_ENABLED="false"

# Media Configuration
# Pixelfed defaults to the vips driver (libvips through PHP FFI); this AMI
# ships php8.4-gd only
IMAGE_DRIVER="gd"
PF_OPTIMIZE_IMAGES="true"
IMAGE_QUALITY="80"
MAX_PHOTO_SIZE="15000"
MAX_CAPTION_LENGTH="500"
MAX_ALBUM_LENGTH="4"

# Instance URL Configuration
APP_URL="https://${Hostname}"
APP_DOMAIN="${Hostname}"
ADMIN_DOMAIN="${Hostname}"
SESSION_DOMAIN="${Hostname}"
TRUST_PROXIES="*"

# Database Configuration
DB_CONNECTION="mysql"
DB_HOST=${DbCluster.Endpoint.Address}
DB_PORT=${DbCluster.Endpoint.Port}
DB_DATABASE="pixelfed"
DB_USERNAME=$DB_USERNAME
DB_PASSWORD="$DB_PASSWORD"

# Redis Configuration
REDIS_CLIENT="predis"
REDIS_SCHEME="tcp"
REDIS_HOST=$REDIS_HOST
REDIS_PASSWORD="null"
REDIS_PORT=$REDIS_PORT

# Laravel Configuration
SESSION_DRIVER="database"
CACHE_DRIVER="redis"
QUEUE_DRIVER="redis"
BROADCAST_DRIVER="log"
LOG_CHANNEL="stack"
HORIZON_PREFIX="horizon-"

# ActivityPub Configuration
ACTIVITY_PUB="${ActivityPubEnabled}"
AP_REMOTE_FOLLOW="${ActivityPubEnabled}"
AP_INBOX="${ActivityPubEnabled}"
AP_OUTBOX="${ActivityPubEnabled}"
AP_SHAREDINBOX="${ActivityPubEnabled}"

# Experimental Configuration
EXP_EMC="true"

## Mastodon Login
PF_LOGIN_WITH_MASTODON_ENABLED="${MastodonLoginEnabled}"
PF_LOGIN_WITH_MASTODON_SKIP_EMAIL="${MastodonLoginSkipEmailVerification}"
PF_LOGIN_WITH_MASTODON_DOMAINS="${MastodonLoginCustomDomains}"
PF_LOGIN_WITH_MASTODON_ONLY_DEFAULT="${MastodonLoginOnlyDefaultDomains}"
PF_LOGIN_WITH_MASTODON_ONLY_CUSTOM="${MastodonLoginOnlyCustomDomains}"
PF_LOGIN_WITH_MASTODON_ENFORCE_MAX_USES="${MastodonLoginEnforceMaxUses}"
PF_LOGIN_WITH_MASTODON_MAX_USES_LIMIT="${MastodonLoginMaxUsesLimit}"

## Mail Configuration (Post-Installer)
MAIL_DRIVER=ses
MAIL_FROM_ADDRESS="pixelfed@${HostedZoneName}"
MAIL_FROM_NAME="${Name}"
SES_KEY="$ACCESS_KEY_ID"
SES_REGION=${AWS::Region}
SES_SECRET="$SECRET_ACCESS_KEY"

## S3 Configuration (Post-Installer)
PF_ENABLE_CLOUD=true
FILESYSTEM_DRIVER=local
FILESYSTEM_CLOUD=s3
AWS_ACCESS_KEY_ID=$ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY="$SECRET_ACCESS_KEY"
AWS_DEFAULT_REGION=${AWS::Region}
AWS_BUCKET=${AssetsBucketName}
#AWS_URL=
#AWS_ENDPOINT=
#AWS_USE_PATH_STYLE_ENDPOINT=false
EOF
umask 022
chown root:www-data /usr/share/webapps/pixelfed/.env
chmod 0640 /usr/share/webapps/pixelfed/.env

cd /usr/share/webapps/pixelfed
if [ -e /data/.copy_done ]
then
    echo "directory has already been copied - removing default storage"
    # otherwise the symlink below would go inside it and uploads would stay on the root volume
    rm -rf storage || fail "failed to remove default storage"
    echo "default storage removed successfully"
else
    mv storage /data || fail "failed to move default storage to /data"
    touch /data/.copy_done
    echo "default storage moved successfully"
fi
ln -s /data/storage storage || fail "could not link storage to /data/storage"

# Run artisan as the web user: since v0.12.11 Laravel logs to a daily file
# (storage/logs/laravel-YYYY-MM-DD.log), and a file first created by root
# can't be appended to by Apache, which turns every request into a 500.
# First hand back files left root-owned by earlier versions' boot-time runs.
chown -R www-data:www-data /usr/share/webapps/pixelfed/storage/ /usr/share/webapps/pixelfed/bootstrap/cache/
function artisan() {
  sudo -u www-data php artisan "$@"
}
# the health check below doesn't check the schema, so a failed migration must fail here
artisan migrate --force || fail "artisan migrate failed"
artisan storage:link
artisan route:cache
artisan view:cache
artisan config:cache
# the cached config holds every credential from .env
chmod 0640 /usr/share/webapps/pixelfed/bootstrap/cache/config.php
artisan horizon:install
artisan horizon:publish
artisan passport:keys
artisan passport:install

# the scheduler runs every minute and creates each new day's log file, so it
# must run as www-data too (it used to run from root's crontab)
echo "* * * * * /usr/bin/php /usr/share/webapps/pixelfed/artisan schedule:run >> /dev/null 2>&1" | crontab -u www-data -

systemctl enable apache2 && systemctl start apache2

cat <<EOF > /etc/systemd/system/pixelfed.service
[Unit]
Description=Pixelfed task queueing via Laravel Horizon
After=network.target
Requires=apache2.service

[Service]
Type=simple
ExecStart=/usr/bin/php /usr/share/webapps/pixelfed/artisan horizon
User=www-data
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reexec
systemctl enable pixelfed && systemctl start pixelfed

# Pixelfed v0.15.2 serves home, local and network timelines from the Redis
# cache by default (it used to need EXP_CHT/EXP_CPT), so feeds cached by
# earlier versions must be rebuilt once from the database. Home feeds are
# queued to Horizon; the marker on the data volume makes this a one-time step
# per stack, also across instance replacements.
HOME_FEED_MARKER=/data/.home_feed_rebuild_v0.15.2_done
if [ ! -e "$HOME_FEED_MARKER" ]; then
  if artisan app:home-feed-rebuild --all --local --network --force; then
    touch "$HOME_FEED_MARKER"
  else
    echo "WARNING: home feed rebuild failed; run it by hand: php artisan app:home-feed-rebuild --all --local --network --force"
  fi
fi

# signal success only once the app answers the ALB health check path,
# not merely when systemctl returns
success=1
for i in $(seq 1 60); do
  if curl -sfk -o /dev/null https://127.0.0.1/api/service/health-check; then
    success=0
    break
  fi
  sleep 10
done
cfn-signal --exit-code $success --stack ${AWS::StackName} --resource Asg --region ${AWS::Region}
