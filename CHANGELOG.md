# Unreleased

* Boot now fails (signals CloudFormation FAILURE) when `artisan migrate` fails, when the storage directory can't be moved to or linked from the data volume, and instead of configuring Pixelfed with a secret that is missing, empty or `null` (a failed Secrets Manager or Parameter Store fetch, or a failed `check-secrets.py`). Before, these failures were logged and the health check (which doesn't check the schema) still passed, so a failed migration or storage left on the root volume went unnoticed.

# 3.0.0

**Upgrade notes for existing 2.x stacks. Plan a 30-minute maintenance window.**

* Before you update, take a manual snapshot of the Aurora cluster: RDS console, the stack's `DbCluster`, Actions, Take snapshot. The update runs Pixelfed's v0.12.12 to v0.15.2 database migrations, and you can't roll the database back afterwards. A snapshot of the data volume (EC2 console, the stack's `AsgDataVolume`) is a good idea too.
* Update the stack with the 3.0.0 template and keep your existing parameter values.
* What the update does:
  * The site is offline while the instance is replaced: the 2.x instance is stopped first, then the new Debian 13 instance starts, runs the database migrations and rebuilds the cached timelines. In our test with a small server the stack update took under 3 minutes, and the site was unavailable for about 1.5 minutes. A large database takes longer to migrate.
  * ElastiCache Redis, Aurora MySQL, the S3 bucket and the data volume are kept as they are; Aurora MySQL stays on `8.0.mysql_aurora.3.10.6`.
  * If the new instance fails to come up, the update rolls back to the 2.x instance. If the migrations had already run, restore the snapshot before you retry.
* After the update:
  * For up to 30 minutes after the update, `/api/v1/instance` (and apps that read it) can still report v0.12.12: Pixelfed caches that response in Redis for 30 minutes and doesn't clear it on upgrade. The site itself runs v0.15.2 from the start.
  * You don't need to run anything. The update runs the migrations and the home, local and network timeline rebuild that Pixelfed v0.15.2 asks for (`php artisan app:home-feed-rebuild --all --local --network --force`) on its first boot. The home feed rebuild runs in the background on the Horizon queue, so on a large server feeds can take a few minutes to fill.
  * The SSH user for the EC2 key pair is now `admin` (was `ubuntu`). Session Manager access is unchanged.
  * The Horizon dashboard moved from `/horizon` to `/admin/horizon` (`/horizon` redirects).
  * If you changed files on the instance by hand (`.env`, Apache or PHP settings), the new instance won't have those changes; reapply them.

**Changes**

* Upgrade Pixelfed from v0.12.12 to v0.15.2. See the release notes for [v0.13.0](https://github.com/pixelfed/pixelfed/releases/tag/v0.13.0) through [v0.15.2](https://github.com/pixelfed/pixelfed/releases/tag/v0.15.2).
  * Featured collections, consent-respecting quote posts (FEP-044f), followers and block sync across servers (FEP-8fcf, FEP-070c), group direct messages (API only so far), and many federation and timeline fixes.
  * Security: v0.15.2 asks every non-Docker server to run PHP 8.4.27 or later, for two PHP CVEs. This AMI has Debian's PHP 8.4.29.
  * Home, local and network timelines are now always served from the Redis cache (the `EXP_CHT`/`EXP_CPT` experiments were removed); see the upgrade notes for the one-time rebuild.
  * New registrations must confirm a minimum age (16 by default; set `PF_MIN_REGISTRATION_AGE` in `.env` to change it).
  * Horizon gained a `deliver` queue supervisor for ActivityPub delivery; Horizon and Pulse moved under `/admin`.
  * `IMAGE_DRIVER` stays `gd`. Pixelfed's default is libvips, which this AMI doesn't ship.
* Base image is now Debian 13 (trixie) instead of Ubuntu 24.04, with PHP 8.4 from Debian (was PHP 8.3). Debian provides free security updates for its full package set, where Ubuntu LTS puts many of them behind Ubuntu Pro.
  * The SSH user for the EC2 key pair is now `admin` (was `ubuntu`).
  * Added the `php8.4-intl` extension, which Pixelfed v0.15 requires. Dropped packages the AMI never used: PHP-FPM (its service ran alongside Apache's mod_php), php-cgi, php-dev, php-memcached, `zlib1g-dev` and `nfs-common`. The MySQL client is now Debian's MariaDB client.
  * `www-data` keeps UID/GID 33, so the files on the data volume keep their owner.
* Fix: in 2.2.x the Laravel application log never reached CloudWatch Logs. Since Pixelfed v0.12.11 Laravel writes a daily file (`storage/logs/laravel-YYYY-MM-DD.log`), and the agent was still watching `laravel.log`. It now collects `laravel-*.log` into the app log group.
* Security hardening: `/opt/oe/patterns/secret.json` and `instance.json` are created root-only, and the app's `.env` and cached config (`bootstrap/cache/config.php`) are readable only by root and `www-data`. Before, they were world-readable on the instance.
* Upgrade oe-patterns-cdk-common 4.7.0 -> 4.11.0. The Redis endpoint wait added in 2.2.1 now comes from cdk-common (`ElasticacheRedis.wait_for_endpoint_user_data()`), with the same IAM permission. 4.9.0 cuts the system log group's retention from 2 years to 90 days, so on update CloudWatch expires system log events older than 90 days (boot, syslog, auth.log, Apache logs). The app log group keeps 2 years.
* ElastiCache stays Redis OSS 7.0: Pixelfed v0.15.2 uses no command that needs Redis 7.2 or later, so this release has no Valkey migration.
* aws-marketplace-utilities packer scripts 1.10.0 -> 1.13.0
* Bump versioned AMI parameter to `AsgAmiIdv300`

# 2.2.1

* Fix: a new stack could intermittently fail on first boot (the instance reported a failure signal and the stack rolled back; older versions could finish with a site that returned HTTP 500). The Redis address was sometimes passed to the instance before the Redis cluster had one. The instance now looks up the Redis endpoint when it boots and waits up to 5 minutes for the cluster to be available.
* The instance role can now read its own Redis cluster's details (`elasticache:DescribeCacheClusters`, scoped to that cluster).
* The Auto Scaling group's signal timeout is now 25 minutes (was 15) to cover the Redis wait plus the application health check.
* Bump versioned AMI parameter to `AsgAmiIdv221`

# 2.2.0

* Upgrade Pixelfed v0.12.7 -> v0.12.12
  * Upstream moved to Laravel 13 and split Horizon into priority-based supervisors (v0.12.11); `horizon:publish` at boot picks up the new config
  * Pin `IMAGE_DRIVER="gd"` in `.env`: v0.12.12 changed the default image driver to libvips, which this AMI doesn't install
  * hCaptcha settings were renamed upstream (`CAPTCHA_SITEKEY`/`CAPTCHA_SECRET` -> `CAPTCHA_H_SITEKEY`/`CAPTCHA_H_SECRET`); if you enabled hCaptcha, re-enter the keys in the admin settings
  * `APP_LOCALE` is now a locale tag (`en-US`); the pattern leaves it at the upstream default
  * No database migrations in v0.12.12; earlier ones run through `php artisan migrate --force` at boot
* Fix: boot-time `php artisan` commands and the per-minute scheduler now run as `www-data` instead of root. Since v0.12.11, Laravel logs to a daily file, and a day's log created by root couldn't be written by Apache, which made every request return HTTP 500. Boot also hands any root-owned files left in `storage/` and `bootstrap/cache/` back to `www-data`.
* Fix: the ASG signal now waits for the ALB health check path (`/api/service/health-check`) to answer, up to 10 minutes, instead of reporting whether `systemctl start` returned. A broken app now fails the deploy instead of passing it.
* Fix: the generated Laravel `APP_KEY` was stored with a trailing newline (from `php artisan key:generate --show`), which ended up inside the quoted `APP_KEY` value in `.env`. New keys are stripped, and boot repairs keys stored by earlier versions in place (the key itself doesn't change, so sessions and encrypted data stay valid).
* Upgrade oe-patterns-cdk-common 4.5.2 -> 4.7.0: Aurora MySQL `8.0.mysql_aurora.3.04.2` -> `8.0.mysql_aurora.3.10.6` (LTS). Aurora MySQL 3.04 is past end of standard support. The stack update upgrades the cluster in place; the database is offline for a few minutes, so run it in a maintenance window.
* devenv 2.8.4 -> 2.8.7
* Bump versioned AMI parameter to `AsgAmiIdv220`

# 2.1.0

* Upgrade to Pixelfed v0.12.7 (from v0.12.4)
* Upgrade to OE devenv 2.8.4 (from 2.5.3); requires `--break-system-packages` for pip3 install (Ubuntu 24.04 / PEP 668)
* Upgrade to CDK 2.225.0 (from 2.120.0)
* Upgrade to OE Common Constructs 4.5.1 (from 4.1.2)
* Upgrade to OE Utilities 1.10.0 (packer SCRIPT_VERSION + common.mk)
* Adopt versioned AMI parameter convention (`AsgAmiIdv210`); `Asg()` now requires explicit `ami_id=AMI_ID`
* Remove hardcoded VPC parameters from `Makefile` deploy target - CDK now creates a fresh VPC per deploy (matches taskcat/mastodon convention)
* Switch deploy command from `docker-compose` (V1) to `docker compose` (V2)
* Rebrand AWS Marketplace listing to "Pixelfed on AWS by FOSSonCloud" with new FOSSonCloud logo (apply via `make marketplace-rebrand`)
* Flatten Marketplace pricing to $0.02/hr across all instance dimensions (apply via `make marketplace-reprice`)
* Add `test/integration/` with playwright integration tests modeled on `aws-marketplace-oe-patterns-mastodon`. Includes a headline `test_upload_photo_lands_in_s3` that logs in via the UI, POSTs to `/api/v1/media` with the cookie session, and asserts the upload appears in the AssetsBucket within 30s. 11 tests total: HTTPS/TLS health, instance API version pin, CFN stack + EC2 + S3 infrastructure checks, homepage + login UI smoke, photo upload to S3.

# 2.0.0

* Upgrade devenv to 2.5.3
* Upgrade oe-patterns-cdk-common to 4.1.1
  * Upgrade MySQL to 8.0 (*update causes downtime*)
* Upgrade cdk to 2.120.0
* Upgrade Pixelfed to v0.12.4

# 1.1.0

* Upgrade to Pixelfed v0.11.9
* Add ActivityPubEnabled parameter
* Enable Mastodon Login feature
* Add health check URI

# 1.0.0

* Initial development
