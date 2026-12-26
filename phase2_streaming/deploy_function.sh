#!/usr/bin/env bash
# Create the validation function (task 2.3) and connect it to the streaming-sink container.
# Run in Azure Cloud Shell (Bash), next to validation_function.zip. Safe to run again.
set -euo pipefail

GROUP="rg-globalmart-cw2"
REGION="japaneast"
DATA_ACCOUNT="globalmartdheena01"      # holds the streaming-sink container
HOST_ACCOUNT="stfuncdheena01"          # the function's own small storage account
APP="func-globalmart-dheena01"
FUNCTION="validate_window"

echo "1/6 Turning on the Azure services we need..."
for provider in Microsoft.Web Microsoft.EventGrid Microsoft.Insights Microsoft.OperationalInsights; do
  az provider register --namespace "$provider" --wait
done

echo "2/6 Creating the function's storage account..."
az storage account create --name "$HOST_ACCOUNT" --resource-group "$GROUP" \
  --location "$REGION" --sku Standard_LRS --allow-blob-public-access false --output none

echo "3/6 Creating the function app..."
if ! az functionapp show --name "$APP" --resource-group "$GROUP" --output none 2>/dev/null; then
  az functionapp create --name "$APP" --resource-group "$GROUP" \
    --storage-account "$HOST_ACCOUNT" --flexconsumption-location "$REGION" \
    --runtime python --runtime-version 3.12 --output none
fi

echo "4/6 Letting it read your data storage..."
CONNECTION=$(az storage account show-connection-string --name "$DATA_ACCOUNT" \
  --resource-group "$GROUP" --query connectionString --output tsv)
az functionapp config appsettings set --name "$APP" --resource-group "$GROUP" \
  --settings "SinkStorage=$CONNECTION" --output none

echo "5/6 Uploading the code (a few minutes)..."
az functionapp deployment source config-zip --name "$APP" --resource-group "$GROUP" \
  --src validation_function.zip --build-remote true --output none

echo "6/6 Connecting new files to the function..."
KEY=""
for _ in $(seq 1 20); do
  KEY=$(az functionapp keys list --name "$APP" --resource-group "$GROUP" \
    --query "systemKeys.blobs_extension" --output tsv 2>/dev/null || true)
  [ -n "$KEY" ] && break
  sleep 15
done
if [ -z "$KEY" ]; then
  echo "The function has not started yet. Wait 5 minutes and run this script again."
  exit 1
fi
SOURCE=$(az storage account show --name "$DATA_ACCOUNT" --resource-group "$GROUP" --query id --output tsv)
az eventgrid event-subscription create --name streaming-sink-files \
  --source-resource-id "$SOURCE" \
  --endpoint "https://$APP.azurewebsites.net/runtime/webhooks/blobs?functionName=Host.Functions.$FUNCTION&code=$KEY" \
  --included-event-types Microsoft.Storage.BlobCreated \
  --subject-begins-with /blobServices/default/containers/streaming-sink/ \
  --subject-ends-with .json --output none

echo "DONE. The function is live."
