# Azure live deployment

This deployment runs the repository's existing six-service Docker Compose stack on one Ubuntu VM. It keeps PostgreSQL, Redis, Qdrant, the API, frontend, and Caddy together, so the existing service names and persistent Docker volumes work without an architecture rewrite.

The script creates a separate resource group, a Standard_B2s Linux VM, a 64 GiB Standard SSD, a static public IP with an Azure DNS name, and a network security group. Only ports 80 and 443 are reachable from the internet; SSH is closed. Caddy uses the Azure DNS name to provision HTTPS. The VM polls the public GitHub `main` branch every five minutes and rebuilds the Compose stack when a new commit appears.

## Estimated cost

The reviewed UAE North retail rates are approximately:

- Standard_B2s compute: `$0.0499/hour`, or about `$36.43` for 730 hours.
- 64 GiB Standard SSD LRS: `$5.76/month`.
- Static Standard IPv4 address: `$0.005/hour`, or about `$3.65` for 730 hours.

That is about **$45.84/month** before tax, usage above the included first 100 GB of monthly outbound transfer, and any account-specific credits or discounts. Compute is charged while the VM is running. Deallocating it stops compute charges, but the disk and public IP can continue to cost money. These are retail estimates; check the signed-in Azure pricing calculator and subscription offer before deployment.

The estimate uses Microsoft's [Retail Prices API for UAE North B2s](https://prices.azure.com/api/retail/prices?%24filter=serviceName%20eq%20%27Virtual%20Machines%27%20and%20armRegionName%20eq%20%27uaenorth%27%20and%20skuName%20eq%20%27B2s%27%20and%20priceType%20eq%20%27Consumption%27&%24top=100), [E6 Standard SSD LRS](https://prices.azure.com/api/retail/prices?%24filter=serviceName%20eq%20%27Storage%27%20and%20armRegionName%20eq%20%27uaenorth%27%20and%20productName%20eq%20%27Standard%20SSD%20Managed%20Disks%27%20and%20skuName%20eq%20%27E6%20LRS%27%20and%20priceType%20eq%20%27Consumption%27&%24top=100), and [Standard IPv4](https://prices.azure.com/api/retail/prices?%24filter=serviceName%20eq%20%27Virtual%20Network%27%20and%20armRegionName%20eq%20%27uaenorth%27%20and%20productName%20eq%20%27IP%20Addresses%27%20and%20skuName%20eq%20%27Standard%27&%24top=100). Microsoft lists the first 100 GB/month of outbound transfer as free in its [bandwidth pricing](https://azure.microsoft.com/en-us/pricing/details/bandwidth/).

## Deploy

Prerequisites: Azure CLI, OpenSSH Client, a signed-in Azure account with permission to create resources, and a subscription/location that allows the selected VM size.

```powershell
az login
.\deploy\azure\deploy.ps1 -ResourceGroupName rg-aqar-ai-live -Location uaenorth
```

The script generates a DNS label and a local SSH key under `deploy/azure/.local/`; that directory is ignored by Git. The SSH public key is installed on the VM, but inbound SSH remains closed. The output URL will look like `https://aqar-ai-<suffix>.uaenorth.cloudapp.azure.com`.

Cloud-init installs Docker Compose, creates random PostgreSQL/JWT secrets on the VM, starts the application, waits for the API, then downloads and indexes the project's documented public Kaggle dataset. The raw dataset and all Compose volumes, including agent-memory checkpoints, live on the VM's managed disk and are not committed to GitHub. The API container is granted write access to the dataset directory. A failed dataset download leaves the application running with an empty index; inspect `/var/log/aqar-bootstrap.log` and the VM's container logs if that happens. The update timer is still enabled after a failed initial import.

The initial image build and vector indexing can take several minutes. Later commits pushed to `main` are detected by a systemd timer and deployed automatically. The VM does not require a GitHub token because the repository is public.

## Operations

```powershell
az vm get-instance-view --resource-group rg-aqar-ai-live --name aqar-ai-live --query "instanceView.statuses[].displayStatus" -o tsv
az vm run-command invoke --resource-group rg-aqar-ai-live --name aqar-ai-live --command-id RunShellScript --scripts "docker compose -f /opt/aqar-ai/deploy/docker-compose.yml --env-file /opt/aqar-ai/deploy/.env ps"
```

The backup script writes PostgreSQL dumps, Qdrant snapshots, and a consistent SQLite agent-memory backup to `deploy/backups` on the VM disk. Copy those backups off the VM before deleting the resource group; they are not replicated to a separate storage account.
