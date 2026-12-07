# Google Cloud global external Application Load Balancer

The Terraform example creates a global IPv4 address, HTTPS forwarding rule and target proxy, URL map, managed certificate, explicit SSL policy, and a backend bucket backed by a new empty private Cloud Storage bucket. It creates no VMs and grants no public access to storage. An HTTP request to the empty private origin can return an error even when the edge handshake succeeds. The test measures TLS before HTTP.

The policy uses the RESTRICTED profile, a TLS 1.2 minimum and `post_quantum_key_exchange = ENABLED`. The acceptance check sends TLS 1.3 offers. It checks compatibility with hybrid and classical clients on the frontend. [Google Cloud post-quantum TLS](https://docs.cloud.google.com/load-balancing/docs/post-quantum-tls) · [Global load balancer with backend buckets](https://docs.cloud.google.com/load-balancing/docs/https/setup-global-ext-https-buckets) · [Pinned provider SSL policy](https://registry.terraform.io/providers/hashicorp/google/7.34.0/docs/resources/compute_ssl_policy)

## Deploy and check

Use a billing-enabled staging project with Compute Engine and Cloud Storage APIs enabled, permissions to create the listed resources, Terraform 1.5+ (below 2.0), and application default credentials for that project. Supply a globally unique unused storage bucket name and an unused DNS hostname you control. Copy `gcp/terraform.tfvars.example.json` to `gcp/config.local.tfvars.json` and edit its values. Set `EDGE_HOST` to the same hostname.

Run the commands from the package root. Review the saved plan before applying:

```sh
terraform -chdir=gcp init
terraform -chdir=gcp validate
terraform -chdir=gcp plan -var-file=config.local.tfvars.json -out=staging.plan
terraform -chdir=gcp apply staging.plan
terraform -chdir=gcp output
```

Create an A record for the staging hostname pointing to `edge_ipv4`. Check for conflicting A or AAAA records. Wait for the Google-managed certificate to become `ACTIVE` and the edge to serve it. Certificate provisioning and DNS can take time. With `PROJECT_ID` set to the project from the variable file:

```sh
gcloud compute ssl-certificates describe "$(terraform -chdir=gcp output -raw certificate_name)" --global --project "$PROJECT_ID" --format='value(managed.status)'
python3.15 shared/cloud_check.py "https://$EDGE_HOST" --profile gcp-alb --expect compatible --out runs/gcp-live
```

Record the result with your configuration. To capture the configured policy, use `gcloud compute ssl-policies describe` for the global policy named `<prefix>-tls`. The mixed offer reports what that connection negotiated. The classical-only offer answers whether that client could also connect.

## Teardown

Remove the DNS record created for the example. Keep the Terraform state and lock file for teardown. From the package root, review the destroy plan before applying it:

```sh
terraform -chdir=gcp plan -destroy -var-file=config.local.tfvars.json -out=remove.plan
terraform -chdir=gcp apply remove.plan
```

Leave the dedicated bucket empty. The template sets `force_destroy` to false, so unexpected objects require the bucket owner to inspect them before deletion. [Template](main.tf.json) · [Sample report](../samples/gcp-alb/report.html) · [Shared quickstart](../README.md)
