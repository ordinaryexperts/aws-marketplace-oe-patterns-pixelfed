# Unreleased

* Fix: first boot intermittently failed with Predis connecting to `tcp://:` (migration `2021_08_30_add_software_column` failed, then `config:cache` baked in a blank Redis host and every request returned HTTP 500). CloudFormation could create the launch template while the Redis cluster was still in its eventual consistency check, before the node had an endpoint, so `Fn::GetAtt RedisCluster.RedisEndpoint.Address`/`.Port` resolved to empty strings in `.env`. Boot now looks the endpoint up with `elasticache:DescribeCacheClusters`, waits up to 5 minutes for the cluster to be `available`, and fails the deploy with a clear message (including the last status seen) if it never is. The ASG creation/update signal timeout goes from 15 to 25 minutes to cover that wait plus the 10-minute health check.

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
