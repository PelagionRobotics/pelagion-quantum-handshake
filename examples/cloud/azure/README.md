# Azure Front Door Standard

The ARM template deploys a Front Door Standard profile, endpoint, origin group, HTTPS origin, custom domain and route. The custom domain uses a Microsoft-managed certificate and the explicit `Standard` key-exchange policy. The report measures the **client-to-Front Door** connection. The route uses HTTPS to the origin and checks its certificate name. Origin TLS negotiates separately. [Key-exchange policy](https://learn.microsoft.com/en-us/azure/frontdoor/tls-key-exchange-policy) · [Custom-domain resource fields](https://learn.microsoft.com/en-us/azure/templates/microsoft.cdn/2026-07-01/profiles/customdomains)

## Inputs

Use a staging subscription with the Microsoft.Cdn resource provider registered, an **existing HTTPS origin you operate** with a valid matching certificate and healthy `HEAD /` response, and an unused custom subdomain. Front Door sends health probes to the origin. Use a new dedicated resource group. Copy `azure/parameters.example.json` to `azure/parameters.local.json`. Set a globally unique endpoint name, the staging subdomain, and the origin hostname without a scheme. Set `RG` to the new group name and `LOCATION` to an Azure resource group region.

## Deploy in two phases

From the package root, confirm the subscription and create the dedicated group. The first deployment leaves the custom domain unbound while Azure verifies DNS ownership. Verify that `RG` is new and reserved for this example.

```sh
az account show --query '{subscription:id,name:name}' -o table
az group create --name "$RG" --location "$LOCATION"
az deployment group validate -g "$RG" --template-file azure/edge.arm.json --parameters @azure/parameters.local.json
az deployment group what-if -g "$RG" --template-file azure/edge.arm.json --parameters @azure/parameters.local.json
az deployment group create -g "$RG" -n pqtls-prepare --template-file azure/edge.arm.json --parameters @azure/parameters.local.json
az deployment group show -g "$RG" -n pqtls-prepare --query properties.outputs -o json
```

Set `PROFILE` to the profile name in your parameter file. Retrieve the TXT validation token. Publish it at `_dnsauth.<your-staging-hostname>`, following your DNS provider's convention for relative record names. Add a direct CNAME from the staging hostname to the returned `endpointHostname`. Wait for domain validation to show Approved.

```sh
az afd custom-domain show -g "$RG" --profile-name "$PROFILE" --custom-domain-name staging-domain --query '{state:domainValidationState,token:validationProperties.validationToken}' -o json
az deployment group create -g "$RG" -n pqtls-bind --template-file azure/edge.arm.json --parameters @azure/parameters.local.json bindDomain=true
```

Wait for the route association and managed certificate deployment to finish. Set `EDGE_HOST` to the custom hostname. A pending certificate, DNS error or incorrect hostname produces inconclusive evidence. The expected behavior for this Standard-policy example is compatibility.

```sh
python3.15 shared/cloud_check.py "https://$EDGE_HOST" --profile azure-front-door --expect compatible --out runs/azure-live
```

Save the applied domain TLS settings with the report. The generated default endpoint always uses its own default policy; use the **custom domain** for this example. [Domain validation and association](https://learn.microsoft.com/en-us/azure/frontdoor/standard-premium/how-to-add-custom-domain) · [Route schema](https://learn.microsoft.com/en-us/azure/templates/microsoft.cdn/2026-07-01/profiles/afdendpoints/routes)

## Teardown

Remove the example CNAME and TXT records from your DNS zone. Review the group contents, then delete only the dedicated group you created. The existing external origin is outside that group.

```sh
az resource list -g "$RG" --query '[].{type:type,name:name}' -o table
az group delete --name "$RG"
```

[Template](edge.arm.json) · [Sample report](../samples/azure-front-door/report.html) · [Shared quickstart](../README.md)
