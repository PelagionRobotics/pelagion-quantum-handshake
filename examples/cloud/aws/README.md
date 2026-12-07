# AWS Application Load Balancer

This template creates one internet-facing ALB, a security group limited to your tester's IPv4 CIDR, and a port 443 listener returning a fixed HTTP 200. The listener uses `ELBSecurityPolicy-TLS13-1-3-PQ-2025-09`. The sample concerns the incoming TLS connection. No application server is needed.

## Inputs

Use a staging account and Region, an existing VPC with two public subnets in **different Availability Zones**, an issued regional ACM certificate for a DNS name you control, and your tester's public egress IPv4 address. The subnets must meet ALB sizing, available-address and internet-gateway requirements. Prefer a new subdomain. Copy `aws/parameters.example.json` to `aws/parameters.local.json` and replace the example values. The existing VPC, subnets and certificate stay outside the stack.

Connection logs are optional. To enable them, supply an existing same-Region S3 bucket that accepts ELB log delivery under `pqtls-staging/AWSLogs/<account-id>/` with the AWS-documented bucket policy and encryption settings. The template does not edit that bucket. [AWS log-delivery setup](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/enable-connection-logging.html)

## Deploy and check

Run from the package root with the AWS CLI configured for the intended staging account. Set `AWS_REGION` and `EDGE_HOST` to your actual Region and certificate hostname.

```sh
aws sts get-caller-identity
aws cloudformation validate-template --region "$AWS_REGION" --template-body file://aws/edge.cfn.json
aws cloudformation create-stack --region "$AWS_REGION" --stack-name pqtls-staging-edge --template-body file://aws/edge.cfn.json --parameters file://aws/parameters.local.json
aws cloudformation wait stack-create-complete --region "$AWS_REGION" --stack-name pqtls-staging-edge
aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name pqtls-staging-edge --query 'Stacks[0].Outputs' --output table
```

Create a DNS CNAME from the new subdomain to `EdgeDnsName` (or a suitable Route 53 alias). Wait until it resolves. Probe the **certificate hostname**, including the https scheme, to verify its identity. Expected behavior for this sample is hybrid support with classical compatibility.

```sh
python3.15 shared/cloud_check.py "https://$EDGE_HOST" --profile aws-alb --expect compatible --out runs/aws-live
```

Use the listener ARN from the stack outputs with `aws elbv2 describe-listeners` to record the applied policy. If logging is enabled, inspect the matching ALB's connection logs after delivery. Use the UTC window in `report.json`, your client egress IP and the listener port. Field 11 is the verification status and field 13 is `tls_keyexchange` in the documented format. Keep each connection separate. A missing log, ambiguous NAT mapping or multiple possible matches should be recorded as uncorrelated. The report generator does not claim that provider logs were collected. [ALB connection log fields](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-connection-logs.html) · [TLS and key-exchange policies](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/describe-ssl-policies.html)

## Teardown

Remove the DNS record created for the example. Delete the dedicated stack and wait for confirmation:

```sh
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name pqtls-staging-edge
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name pqtls-staging-edge
```

If a log-delivery grant was added exclusively for this example, remove that grant according to the bucket owner's process. Apply the owner's retention policy to any log objects.

[Template](edge.cfn.json) · [Sample report](../samples/aws-alb/report.html) · [Shared quickstart](../README.md)
