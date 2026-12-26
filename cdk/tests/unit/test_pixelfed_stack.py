import json

import aws_cdk as core
import aws_cdk.assertions as assertions

from pixelfed.pixelfed_stack import PixelfedStack


def synth():
    app = core.App()
    stack = PixelfedStack(app, "pixelfed")
    return assertions.Template.from_stack(stack)


def _launch_template_user_data(t):
    lts = t.find_resources("AWS::EC2::LaunchTemplate")
    assert len(lts) == 1
    user_data = next(iter(lts.values()))["Properties"]["LaunchTemplateData"]["UserData"]
    return json.dumps(user_data)


def _instance_role_statements(t):
    role = t.find_resources("AWS::IAM::Role")["AsgInstanceRole"]
    return [
        statement
        for policy in role["Properties"].get("Policies", [])
        for statement in policy["PolicyDocument"]["Statement"]
    ]


def _actions(statement):
    actions = statement["Action"]
    return actions if isinstance(actions, list) else [actions]


def test_user_data_does_not_use_redis_endpoint_getatt():
    # CloudFormation can create the launch template while the cache cluster is
    # still in its eventual consistency check, before the node has an
    # endpoint; RedisEndpoint.* then resolves to "" and first boot fails with
    # Predis "tcp://:". The endpoint must be looked up at boot instead.
    # (A comment in user_data.sh names the attribute, so match the Fn::Sub
    # reference and any explicit GetAtt rather than the bare word.)
    user_data = _launch_template_user_data(synth())
    assert "${RedisCluster.RedisEndpoint" not in user_data
    assert '"Fn::GetAtt": ["RedisCluster"' not in user_data


def test_instance_role_can_describe_its_redis_cluster():
    statements = [
        s for s in _instance_role_statements(synth())
        if "elasticache:DescribeCacheClusters" in _actions(s)
    ]
    assert len(statements) == 1
    assert statements[0]["Effect"] == "Allow"
    assert '{"Ref": "RedisCluster"}' in json.dumps(statements[0]["Resource"])


def test_asg_creation_policy_covers_redis_wait_and_health_check():
    # boot waits up to 5 min for Redis and up to 10 min for the health check
    asg = synth().find_resources("AWS::AutoScaling::AutoScalingGroup")["Asg"]
    assert asg["CreationPolicy"]["ResourceSignal"]["Timeout"] == "PT25M"


def test_user_data_uses_cdk_common_redis_wait():
    # the synth-time placeholder is replaced by oe-patterns-cdk-common's
    # boot-time endpoint lookup
    user_data = _launch_template_user_data(synth())
    assert "# REDIS_ENDPOINT_WAIT" not in user_data
    assert "describe-cache-clusters" in user_data
    assert "export REDIS_HOST REDIS_PORT" in user_data


def test_instance_role_has_one_redis_describe_policy():
    role = synth().find_resources("AWS::IAM::Role")["AsgInstanceRole"]
    names = [p["PolicyName"] for p in role["Properties"]["Policies"]]
    assert names.count("AllowDescribeRedisCluster") == 1


def test_ami_parameter_is_versioned_for_3_0_0():
    params = synth().to_json()["Parameters"]
    assert "AsgAmiIdv300" in params
    assert not [p for p in params if p.startswith("AsgAmiIdv") and p != "AsgAmiIdv300"]


def _user_data_source():
    with open("pixelfed/user_data.sh") as f:
        return f.read()


def test_credential_files_are_not_world_readable():
    ud = _user_data_source()
    # secret.json / instance.json are written under umask 077
    assert ud.index("umask 077") < ud.index("/opt/oe/patterns/secret.json")
    # .env is written root-only, then opened to the web user's group only
    env_write = ud.index("cat <<EOF > /usr/share/webapps/pixelfed/.env")
    assert ud.rfind("umask 077", 0, env_write) > ud.rfind("umask 022", 0, env_write)
    assert "chown root:www-data /usr/share/webapps/pixelfed/.env" in ud
    assert "chmod 0640 /usr/share/webapps/pixelfed/.env" in ud
    assert "chmod 0640 /usr/share/webapps/pixelfed/bootstrap/cache/config.php" in ud


def test_home_feeds_rebuilt_once_after_horizon_starts():
    ud = _user_data_source()
    rebuild = ud.index("artisan app:home-feed-rebuild --all --local --network --force")
    assert ud.index("systemctl enable pixelfed && systemctl start pixelfed") < rebuild
    assert "HOME_FEED_MARKER=/data/" in ud
    assert rebuild < ud.index("cfn-signal --exit-code $success")


def _appinstall_source():
    with open("../packer/debian_13_appinstall.sh") as f:
        return f.read()


def test_appinstall_targets_pixelfed_0_15_2_on_debian_php_8_4():
    s = _appinstall_source()
    assert "PIXELFED_VERSION=v0.15.2" in s
    assert "PHP_MIN_VERSION=8.4.27" in s
    assert "version_compare(PHP_VERSION, '$PHP_MIN_VERSION', '>=')" in s
    for pkg in ("php8.4-intl", "php8.4-redis", "php8.4-gd", "libapache2-mod-php8.4"):
        assert pkg in s
    assert "ondrej" not in s
    assert "php8.3" not in s
    assert "SCRIPT_VERSION=1.13.0" in s
    assert "SCRIPT_PREINSTALL=debian_13_preinstall.sh" in s
    assert "set -euxo pipefail" in s


def test_cloudwatch_collects_laravel_daily_logs():
    # since v0.12.11 Laravel logs to storage/logs/laravel-YYYY-MM-DD.log
    s = _appinstall_source()
    assert '"/usr/share/webapps/pixelfed/storage/logs/laravel-*.log"' in s
    assert '"/usr/share/webapps/pixelfed/storage/logs/laravel.log"' not in s
