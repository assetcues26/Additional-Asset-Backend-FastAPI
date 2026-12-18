# Asset AI endpoints

One Azure app. Two routes. Both always return the integration body.

**Base URL**

`https://<your-app>.azurewebsites.net`

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/validation_catalogue` | Check the declared name, date, and cost, then recommend masters |
| `POST` | `/api/additional_asset` | Generate the asset from two photos, then fetch masters. No checks |
| `GET` | `/api/health` | 200 only when both services and the startup checks are ok, otherwise 503 |
| `GET` | `/readyz` | Azure health check. 200 when both processes answer |
| `GET` | `/healthz` | Gateway process is up. Does not call the two services |

Allow **220 seconds** for a photo request. The App Service front end ends the call at 230 seconds. A full validation call is usually about 5–7 seconds. Additional asset on the same laptop photos was 21.3 seconds.

## Integration body

Both routes always return this body, their own error responses included. The gateway's own errors (413, 503, 504) use a short body: `request_id`, `error`, `detail`, `timestamp`. A header is not required. The response header is `X-Response-Format: integration`.

Additional asset no longer has a second (PascalCase) body. A request that still sends the header `X-Response-Format`, the query `?response_format=`, or a `ResponseFormat` field is accepted and the value is ignored.

`error` is a string, `CODE: detail`, or `null`. The HTTP status is the status code, not a field in the body.

## Shared request rules

`Content-Type` is `multipart/form-data` (files) or `application/json` (base64 or data-URL images). Field names are accepted in either case (`AssetImage` or `assetimage`).

| Field | Validation catalogue | Additional asset |
|---|---|---|
| `AssetImage` | One or two photos. The field name is not the role. At least one photo is required when a check runs | Required |
| `BarcodeImage` | The second photo, when the caller has one. It may be the asset, the tag, or another view of both | Required |
| `CustomerId` | Required, positive integer | Required, positive integer |
| `AssetClassId` | Optional. Echoed. Search is scoped to it when sent | Optional Pinecone filter |
| `CategoryId` | Optional. When sent, this is the only catalogue filter besides customer and asset class | Optional Pinecone filter |
| `AssetName` | Required when `AssetNameDescriptionMatch` is true | Ignored |
| `Description` | Sent with the name when you have it | Ignored |
| `AcquisitionCost` or `Cost` | Required, with `AcquisitionDate`, when the cost check is on. At least one of cost or date | Ignored |
| `AcquisitionDate` | `DD-MM-YYYY` or ISO. Returned as `YYYY-MM-DD` | Ignored |
| `Currency` | Optional. Otherwise the customer default, else `INR` | Ignored |

Do not send a tag number. The service reads the tag from the photos and returns `finaltagnumber`.

**Images.** Send 1 or 2 photos. A check with no photo is HTTP 400. The caller does not put a dedicated photo in a dedicated field: the tag may be in `AssetImage`, the asset may be in `BarcodeImage`, or one photo may show both. The service decides from the pixels. With one photo, the checks that need the missing photo fail (the reference validator's single-photo policy; see BACKEND_INTEGRATION_GUIDE.md section 1): a lone tag close-up or a frame with no asset fails name, catalogue, condition and cost; an asset photo with no readable tag returns no tag. The photos together must be at most **1,048,576 bytes** (1 MB). One photo also cannot be larger than that. A larger pair is HTTP 400:

`PAYLOAD_VALIDATION_FAILED: Combined image input is 1100006 bytes; the limit is 1048576 bytes (1 MB)`

JPEG, PNG, GIF, and WEBP are accepted. Each image must be at least 32 bytes.

Subcategory, make, and model are not filters. They are filled from the recommended catalogue row.

## `POST /api/validation_catalogue`

Checks the declared asset, then recommends one master row.

### Check flags

This route only. Additional asset ignores them.

| Flag | When true |
|---|---|
| `TaggingAI` | Master switch |
| `TagNumberCheck` | Tag is read from the photos. There is no input tag to compare |
| `AssetNameDescriptionMatch` | Name and description are compared with the photos. `AssetName` is required |
| `AssetMakeModelMatch` | Catalogue search and the recommended master row |
| `AcquisitionDateCostMatch` | Cost and acquisition-date check. `AcquisitionCost` or `AcquisitionDate` is required |
| `AssetCondition` | Condition object is returned. The photo call still runs when any other check is on |

No flag keys at all: every check is on.

If any flag key is sent, `TaggingAI` is required and an omitted check is false.

| Request | HTTP | `error` |
|---|---|---|
| `TaggingAI` false and any check true | 400 | `TaggingAI must be true when any check flag is enabled` |
| `TaggingAI` true and every check false | 400 | `At least one check flag must be true when TaggingAI is enabled` |
| Name check on, no `AssetName` | 400 | `AssetName is required when AssetNameDescriptionMatch is true` |
| Cost check on, no cost and no date | 400 | `AcquisitionCost or AcquisitionDate is required when AcquisitionDateCostMatch is true` |
| Missing `CustomerId` | 400 | `Missing or invalid required field: customerid` |
| No photo while a check runs | 400 | `At least one of AssetImage or BarcodeImage is required` |
| `TaggingAI` false and every check false | 200 | Inputs echoed. Check fields null. Photos are not read. No model call |

Flag values: `true` / `false`, `1` / `0`, `yes` / `no`, `on` / `off`. Names match in any case, with or without underscores.

### Response fields

| Field | Meaning |
|---|---|
| `request_id` | Id for this call |
| `customerid` | Echo |
| `assetclassid`, `assetclassname` | Class. Id is the caller's when sent. Name comes from the master row |
| `categoryid`, `categoryname` | Recommended category. A sent `CategoryId` is echoed and used as the filter |
| `subcategoryid`, `subcategoryname` | Recommended subcategory |
| `makemodelid`, `makemodel` | Recommended make |
| `modelid`, `model` | Recommended model |
| `finaltagnumber` | The one tag for the UI. Decoded number when a barcode was read, otherwise the OCR number |
| `finaltagsource` | `decoded` or `detected`. Null when no tag was read |
| `barcodereadability` | `Y` digits read, `E` sticker visible but unreadable, `NA` no company tag |
| `barcodeposition` | Always an object: `{"position": "<where the sticker is>"}`. `position` is null when no place was read |
| `ocrconfidence` | Set only for an OCR read. Null for a barcode decode |
| `assetname`, `description` | The declared name and description |
| `detectedAsset` | Asset identified from the photos |
| `detected_description` | Short description from the photos |
| `namedescriptionmatch` | `Y` or `N` |
| `namedescriptionmatchpercent` | 0–100 |
| `reasoning` | Why the name matched or did not |
| `cost` | Declared cost, whole rupees |
| `acquisitiondate` | `YYYY-MM-DD` |
| `currency` | `INR` unless a currency was sent or mapped for the customer |
| `cost_lower_bound`, `cost_upper_bound` | Market band, whole rupees |
| `cost_acceptance_lower`, `cost_acceptance_upper` | Accepted band: market low / 1.5 through market high × 1.5, rounded to whole rupees |
| `cost_range` | That accepted span, `lower-upper`, whole rupees. Example `56667-187500` |
| `cost_check` | `PASS`, `manual review required`, or null when no cost was declared. Never `FAIL` |
| `model_release_year` | From the valuation |
| `acquisition_date_valid` | true or false. Null when the date was not checked |
| `acquisition_date_invalid_reason` | `before_release`, `future_date`, `after_discontinuation`, or `invalid_release_year` |
| `manual_review` | true when a person must look |
| `manual_review_reasons` | `cost_check`, `acquisition_date`, or both |
| `condition` | See below. `condition.summary` is the damage line for the UI |
| `imageReadability` | `Y` asset visible, `E` blank, black, or tag-only. Null when the photo call did not set it |
| `suggested_serial_no` | Serial read from the asset. Not the tag number |
| `suggested_user_name` | Name read from an ID card or a handwritten note on the asset |
| `msg` | Every failed check and manual-review item, one sentence each. Name mismatch uses the AI `reasoning` when present, otherwise a fixed line. Also cost out of range, invalid acquisition year, unreadable or missing barcode, asset not detected, plus the serial or employee note when that also needs a check. Null when nothing failed |
| `error` | Null on success |

The response does not include `pinecone_mode`, `tagnumbersource`, `llm_provider`, `timings_ms`, `llm_usage`, `imageAnalysis`, `predicted_cost`, or `model_end_year`. Those values stay inside the run.

Every input field except the photos is copied back when its value is plain (text up to 4,000 characters, a number, true/false or null; at most 64 fields and 16,000 characters in all). The key is lowercase with no underscores (`AssetTaggingDetailID` comes back as `assettaggingdetailid`). A field this service already fills keeps that value: the recommended category, make, and model are not replaced by the declared names. `AssetImage` and `BarcodeImage` are not copied.

`cost_check` is `manual review required` when the declared cost is a placeholder (0, negative, or at most 7.8), or when it sits outside `cost_acceptance_lower`–`cost_acceptance_upper`. The check value stays `PASS` and `manual_review_reasons` contains `cost_check`.

An invalid acquisition date keeps `cost_check` as `PASS` and adds `acquisition_date` to `manual_review_reasons`.

When `namedescriptionmatch` is `N`, catalogue and cost are not judged. Master ids and cost bounds are null, and so is `suggested_serial_no`. The tag is still read.

### `condition`

Passed through from the photo call. The UI line is `summary`, and it is the same sentence as `condition_summary`.

Stable keys: `grade`, `condition_score`, `overall_score`, `summary`, `condition_summary`, `damage_items`.

### Status codes

| HTTP | When |
|---|---|
| 200 | Processed, including name mismatch, cost review, and date review |
| 400 | Bad payload, missing field, image over 1 MB, `IMAGE_*` |
| 502 | Photo call failed (`PHASE1_*`) |
| 500 | Unhandled server error |
| 503 | Gateway: `SERVICE_BUSY`. Retry after the `Retry-After` header |
| 504 | Gateway: the service did not answer in time |
| 413 | Gateway: the raw HTTP body is over the gateway limit (about 26 MB). The image rule of 1 MB is the one callers hit first |

## `POST /api/additional_asset`

Two photos in. Generated name and fetched masters. No name check, no cost check, no date check. Check flags are ignored.

### Response fields

Same master fields and the same tag fields as validation. `finaltagnumber` and `finaltagsource` are the tag. `barcodereadability`, `barcodeposition`, `ocrconfidence`, and `imageReadability` use those same names.

| Field | Meaning |
|---|---|
| `detectedAsset` | Generated asset name |
| `detected_description` | Generated description |
| `condition` | Same object as validation. `summary` is the UI damage line |
| `imageReadability` | `Y` asset visible, `E` blank, black, or tag-only |
| `suggested_serial_no`, `suggested_user_name` | Same extraction rules as validation |
| `msg` | Asset not detected, unreadable or missing barcode, and the serial or employee note. This route has no name or cost check |
| `currency` | Estimate currency |
| `cost_lower_bound`, `cost_upper_bound` | Market estimate |
| `cost_range` | Null. The market span is `cost_lower_bound`–`cost_upper_bound`. On validation, `cost_range` is the accepted span |
| `cost_acceptance_lower`, `cost_acceptance_upper` | Always null. This route does not accept or reject a declared cost |
| `model_release_year` | From the estimate |
| `error` | Null on success |

Every input except the photos is copied back, with the same key rule as validation. A field this route already fills is left as-is.

This body does not include `tagnumbersource`, `imageAnalysis`, `model_end_year`, `predicted_cost`, `cost_reasoning`, `valuation_confidence`, `llm_provider`, `timings_ms`, or `llm_usage`. Those values stay inside the run and its logs. There is no `namedescriptionmatch`, `cost_check`, `acquisitiondate`, `assetname`, or `manual_review`.

### Status codes

| HTTP | When |
|---|---|
| 200 | Generated, including a soft miss where masters are null |
| 400 | Bad payload, missing image or customer, combined images over 1 MB, `IMAGE_*` |
| 502 | Photo call failed (`PHASE1_*`) |
| 500 | Unhandled server error |

## Fields this API does not return

`detectedtagnumbermatch`, `subcatmodelmatch`, `makemodelmatch`, `categorymatch`, `subcategorymatch`, `finalverdict`, `recommendedmakemodel`, `recommendedmodel`.

`assetid`, `assettaggingdetailid`, `companyid`, `classnumber`, and `taggingai` are not calculated here. When the request sends them, they are copied back with the other input fields.

The recommended row is the plain master fields (`makemodel`, `model`, and the category and subcategory pair). There is no second recommended copy.

## `GET /api/health`

```json
{
  "status": "healthy",
  "service": "asset-ai-gateway",
  "services": {
    "vcr": { "status": "healthy" },
    "aa": { "status": "healthy" }
  },
  "preflight": {
    "vcr": { "status": "ok" },
    "aa": { "status": "ok" }
  }
}
```

`status` is `degraded` or `misconfigured` with HTTP 503 when a service or a startup check is not ok.

## Example

Validation, both photos, name check expected to pass, cost inside a normal laptop band. Replace the two file paths.

```http
POST /api/validation_catalogue HTTP/1.1
Host: <your-app>.azurewebsites.net
X-Response-Format: integration
Content-Type: multipart/form-data
```

| Part | Value |
|---|---|
| `CustomerId` | `1063` |
| `AssetClassId` | `1002` |
| `AssetName` | `Dell laptop` |
| `Description` | `Dell laptop` |
| `AcquisitionDate` | `01-06-2020` |
| `AcquisitionCost` | `105000` |
| `TaggingAI` | `true` |
| `TagNumberCheck` | `true` |
| `AssetNameDescriptionMatch` | `true` |
| `AssetMakeModelMatch` | `true` |
| `AcquisitionDateCostMatch` | `true` |
| `AssetCondition` | `true` |
| `AssetImage` | file, the lid photo |
| `BarcodeImage` | file, the underside photo |

Additional asset is the same host and the same two files. Send only `CustomerId`, `AssetClassId`, `AssetImage`, and `BarcodeImage`.

```http
POST /api/additional_asset HTTP/1.1
```
