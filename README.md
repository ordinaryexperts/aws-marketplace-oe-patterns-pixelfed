# Pixelfed on AWS Pattern

Quickly install Pixelfed in your own AWS account using AWS best practices via the AWS Marketplace. This repository contains the CDK code that generates the CloudFormation for this product.

[Try now on the AWS Marketplace](https://aws.amazon.com/marketplace/pp/prodview-gydorme76n4pe)

[More Details](https://ordinaryexperts.com/products/pixelfed-pattern/)

![Architecture Diagram](https://ordinaryexperts.com/img/products/pixelfed-pattern/pixelfed-aws-diagram.png)

## Deploy with an AI agent

AI coding agents (Claude Code, Codex, Kiro, Cursor and others) can deploy this stack for you. Point your agent at the [deploy guide](https://fossoncloud.com/deploy/pixelfed/) ([Markdown](https://fossoncloud.com/deploy/pixelfed/index.md)), or install the [FOSSonCloud agent skill](https://github.com/ordinaryexperts/fossoncloud-agent-skills) and ask: "Install Pixelfed on AWS". The only step you do yourself is subscribing on AWS Marketplace.

## Getting Started

After subscribing to the product on the AWS Marketplace and provisioning the CloudFormation stack, view the 'FirstUseInstructions' CloudFormation output for initial setup steps.

## Email and the SES sandbox

Pixelfed sends the email confirmation message while the sign-up request is still running. If your AWS account's Amazon SES is still in the sandbox, SES only delivers to verified addresses, so signing up with any other address shows an error page even though the account is created. Before you open sign-ups, either [request SES production access](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html) or verify the addresses you will sign up with in SES.
