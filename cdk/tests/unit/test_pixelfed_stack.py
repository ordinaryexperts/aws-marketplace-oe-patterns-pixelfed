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
