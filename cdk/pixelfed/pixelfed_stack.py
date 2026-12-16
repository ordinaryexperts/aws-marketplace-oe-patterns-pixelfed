import os
import subprocess

from aws_cdk import (
    Aws,
    aws_iam,
    CfnOutput,
    CfnParameter,
    Stack
)
from constructs import Construct

from oe_patterns_cdk_common.alb import Alb
from oe_patterns_cdk_common.asg import Asg
from oe_patterns_cdk_common.assets_bucket import AssetsBucket
from oe_patterns_cdk_common.aurora_cluster import AuroraMysql
from oe_patterns_cdk_common.db_secret import DbSecret
from oe_patterns_cdk_common.dns import Dns
from oe_patterns_cdk_common.elasticache_cluster import ElasticacheRedis
from oe_patterns_cdk_common.ses import Ses
from oe_patterns_cdk_common.util import Util
from oe_patterns_cdk_common.vpc import Vpc

if 'TEMPLATE_VERSION' in os.environ:
    template_version = os.environ['TEMPLATE_VERSION']
else:
    try:
        template_version = subprocess.check_output(["git", "describe", "--always"]).strip().decode('ascii')
    except:
        template_version = "CICD"

AMI_ID="ami-08efbb6aaf4309141" # ordinary-experts-patterns-pixelfed-2.2.0-20261214-1025 (2.2.0 prod AMI, reused for 2.2.1)
NEXT_RELEASE_PREFIX="v221"

class PixelfedStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # vpc
        vpc = Vpc(
            self,
            "Vpc"
        )

        self.name_param = CfnParameter(
            self,
            "Name",
            default="Pixelfed",
            description="Required: The name of this Pixelfed site."
        )

        self.activity_pub_enabled_param = CfnParameter(
            self,
            "ActivityPubEnabled",
            default="true",
            description="Optional: Whether to enable ActivityPub for this instance.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_enabled_param = CfnParameter(
            self,
            "MastodonLoginEnabled",
            default="false",
            description="Optional: Whether to enable login with Mastodon for this instance.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_skip_email_param = CfnParameter(
            self,
            "MastodonLoginSkipEmailVerification",
            default="true",
            description="Optional: To improve the onboarding experience, you can opt to skip the email verification process and automatically verify their email.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_domains_param = CfnParameter(
            self,
            "MastodonLoginCustomDomains",
            default="",
            description="Optional: Comma separated list of custom domains to allow."
        )

        self.login_with_mastodon_only_default_param = CfnParameter(
            self,
            "MastodonLoginOnlyDefaultDomains",
            default="true",
            description="Optional: Allow Sign-in with Mastodon using only the default domains.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_only_custom_param = CfnParameter(
            self,
            "MastodonLoginOnlyCustomDomains",
            default="false",
            description="Optional: Allow Sign-in with Mastodon using only the custom domains you define, in comma separated format.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_enforce_max_uses_param = CfnParameter(
            self,
            "MastodonLoginEnforceMaxUses",
            default="false",
            description="Optional: Using a centralized service operated by pixelfed.org that tracks mastodon imports, you can set a limit of how many times a mastodon account can be imported across all known and reporting Pixelfed instances to prevent the same masto account from abusing this.",
            allowed_values=["true", "false"]
        )

        self.login_with_mastodon_max_uses_limit_param = CfnParameter(
            self,
            "MastodonLoginMaxUsesLimit",
            default="3",
            description="Optional: Integer limit of how many times a Mastodon account can be imported accross all known and reporting Pixelfed instances."
        )

        # dns
        dns = Dns(self, "Dns")

        bucket = AssetsBucket(
            self,
            "AssetsBucket",
            allow_open_cors = True,
            object_ownership_value = "ObjectWriter",
            remove_public_access_block = True
        )

        ses = Ses(
            self,
            "Ses",
            hosted_zone_name=dns.route_53_hosted_zone_name_param.value_as_string,
            additional_iam_user_policies=[bucket.user_policy]
        )

        # db_secret
        db_secret = DbSecret(
            self,
            "DbSecret",
            username = 'pixelfed'
        )

        # redis
        redis = ElasticacheRedis(
            self,
            "Redis",
            vpc=vpc
        )

        asg_update_secret_policy = aws_iam.CfnRole.PolicyProperty(
            policy_document=aws_iam.PolicyDocument(
                statements=[
                    aws_iam.PolicyStatement(
                        effect=aws_iam.Effect.ALLOW,
                        actions=[
                            "secretsmanager:UpdateSecret"
                        ],
                        resources=[
                            f"arn:{Aws.PARTITION}:secretsmanager:{Aws.REGION}:{Aws.ACCOUNT_ID}:secret:{Aws.STACK_NAME}/instance/credentials-*"
                        ]
                    )
                ]
            ),
            policy_name="AllowUpdateInstanceSecret"
        )

        # user_data.sh looks the Redis endpoint up at boot instead of using
        # Fn::GetAtt RedisCluster.RedisEndpoint.*: CloudFormation can create the
        # launch template while the cluster is still in its eventual consistency
        # check, before the node has an endpoint, and the GetAtt then resolves
        # to an empty string.
        asg_describe_redis_policy = aws_iam.CfnRole.PolicyProperty(
            policy_document=aws_iam.PolicyDocument(
                statements=[
                    aws_iam.PolicyStatement(
                        effect=aws_iam.Effect.ALLOW,
                        actions=[
                            "elasticache:DescribeCacheClusters"
                        ],
                        resources=[
                            f"arn:{Aws.PARTITION}:elasticache:{Aws.REGION}:{Aws.ACCOUNT_ID}:cluster:{redis.elasticache_cluster.ref}"
                        ]
                    )
                ]
            ),
            policy_name="AllowDescribeRedisCluster"
        )

        # asg
        with open("pixelfed/user_data.sh") as f:
            user_data_contents = f.read()
        asg = Asg(
            self,
            "Asg",
            additional_iam_role_policies=[asg_update_secret_policy, asg_describe_redis_policy],
            ami_id=AMI_ID,
            ami_id_param_name_suffix=NEXT_RELEASE_PREFIX,
            # boot waits up to 5 min for Redis, then up to 10 min for the
            # health check, before signalling
            create_and_update_timeout_minutes=25,
            default_instance_type="t3.small",
            secret_arns=[db_secret.secret_arn(), ses.secret_arn()],
            singleton = True,
            use_data_volume = True,
            use_graviton = False,
            user_data_contents=user_data_contents,
            user_data_variables={
                "AppName": self.name_param.value_as_string,
                "AssetsBucketName": bucket.bucket_name(),
                "DbSecretArn": db_secret.secret_arn(),
                "Hostname": dns.hostname(),
                "HostedZoneName": dns.route_53_hosted_zone_name_param.value_as_string,
                "InstanceSecretName": Aws.STACK_NAME + "/instance/credentials"
            },
            vpc=vpc
        )


        alb = Alb(
            self,
            "Alb",
            asg=asg,
            health_check_path = "/api/service/health-check",
            vpc=vpc
        )

        asg.asg.target_group_arns = [ alb.target_group.ref ]

        db = AuroraMysql(
            self,
            "Db",
            database_name="pixelfed",
            db_secret=db_secret,
            vpc=vpc
        )
        asg.asg.node.add_dependency(db.db_primary_instance)
        asg.asg.node.add_dependency(ses.generate_smtp_password_custom_resource)

        redis_ingress = Util.add_sg_ingress(redis, asg.sg)
        db_ingress    = Util.add_sg_ingress(db, asg.sg)
        
        dns.add_alb(alb)

        CfnOutput(
            self,
            "FirstUseInstructions",
            description="Instructions for getting started",
            value="""
Click on the DnsSiteUrlOutput link and register a new user. Then you can make that user an admin by connecting to the EC2 instance with SSM Sessions Manager and running this command:

sudo su - root -c 'read -p \"Enter username: \" username && cd /usr/share/webapps/pixelfed && php artisan user:admin $username && php artisan cache:clear'
"""
        )

        parameter_groups = [
            {
                "Label": {
                    "default": "Application Config"
                },
                "Parameters": [
                    self.name_param.logical_id,
                    self.activity_pub_enabled_param.logical_id
                ]
            },
            {
                "Label": {
                    "default": "Mastodon Login Config"
                },
                "Parameters": [
                    self.login_with_mastodon_enabled_param.logical_id,
                    self.login_with_mastodon_skip_email_param.logical_id,
                    self.login_with_mastodon_domains_param.logical_id,
                    self.login_with_mastodon_only_default_param.logical_id,
                    self.login_with_mastodon_only_custom_param.logical_id,
                    self.login_with_mastodon_enforce_max_uses_param.logical_id,
                    self.login_with_mastodon_max_uses_limit_param.logical_id
                ]
            }
        ]
        parameter_groups += alb.metadata_parameter_group()
        parameter_groups += bucket.metadata_parameter_group()
        parameter_groups += db_secret.metadata_parameter_group()
        parameter_groups += db.metadata_parameter_group()
        parameter_groups += dns.metadata_parameter_group()
        parameter_groups += redis.metadata_parameter_group()
        parameter_groups += asg.metadata_parameter_group()
        parameter_groups += ses.metadata_parameter_group()
        parameter_groups += vpc.metadata_parameter_group()

        # AWS::CloudFormation::Interface
        self.template_options.metadata = {
            "OE::Patterns::TemplateVersion": template_version,
            "AWS::CloudFormation::Interface": {
                "ParameterGroups": parameter_groups,
                "ParameterLabels": {
                    self.name_param.logical_id: {
                        "default": "Pixelfed Site Name"
                    },
                    self.activity_pub_enabled_param.logical_id: {
                        "default": "Enable ActivityPub"
                    },
                    self.login_with_mastodon_enabled_param.logical_id: {
                        "default": "Enable Mastodon Login"
                    },
                    self.login_with_mastodon_skip_email_param.logical_id: {
                        "default": "Mastodon Login - Skip Email Verification"
                    },
                    self.login_with_mastodon_domains_param.logical_id: {
                        "default": "Mastodon Login - Custom Domains"
                    },
                    self.login_with_mastodon_only_default_param.logical_id: {
                        "default": "Mastodon Login - Only Default Domains"
                    },
                    self.login_with_mastodon_only_custom_param.logical_id: {
                        "default": "Mastodon Login - Only Custom Domains"
                    },
                    self.login_with_mastodon_enforce_max_uses_param.logical_id: {
                        "default": "Mastodon Login - Enforce Max Uses"
                    },
                    self.login_with_mastodon_max_uses_limit_param.logical_id: {
                        "default": "Mastodon Login - Max Uses Limit"
                    },
                    **alb.metadata_parameter_labels(),
                    **bucket.metadata_parameter_labels(),
                    **db_secret.metadata_parameter_labels(),
                    **db.metadata_parameter_labels(),
                    **dns.metadata_parameter_labels(),
                    **redis.metadata_parameter_labels(),
                    **asg.metadata_parameter_labels(),
                    **ses.metadata_parameter_labels(),
                    **vpc.metadata_parameter_labels()
                }
            }
        }
