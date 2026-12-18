# Tagging AI — backend integration guide

This is the contract for the tagging screen. One host, two POST routes. The route the tagging screen uses is **validation**.

| Method | Path | Use it for |
|---|---|---|
| `POST` | `/api/validation_catalogue` | The tagging screen. Checks the declared name, date, and cost, reads the tag from the photo, and recommends one catalogue row |
| `POST` | `/api/additional_asset` | A new asset from two photos. No checks. See the short section at the end |
| `GET` | `/api/health` | 200 when both services are up |

Allow up to **220 seconds**. A normal validation call is about 5–7 seconds. The Azure front end cuts the call at 230 seconds.

---

## 1. How to call validation

`POST /api/validation_catalogue`

Send either:

- `multipart/form-data` with the photos as files, or
- `application/json` with the photos as base64 strings or data-URLs

Field names are not case-sensitive and underscores are ignored: `CustomerId`, `customerid`, `CUSTOMERID` and `customer_id` are the same input. If one field is sent twice in different spellings, the later one wins. The **response keys are fixed** and are listed below. Do not look for PascalCase in the response.

Validation **always** returns the body in this guide. You do not need a special header. The response includes `X-Response-Format: integration`.

A JSON body can have at most **64 keys**. Custom screen fields must stay inside that limit. Only plain values are copied back: text up to 4,000 characters, numbers, `true`/`false` and `null`, at most 64 fields and 16,000 characters in all. Lists, objects, `NaN`/`Infinity` and longer text are accepted as input but not copied back.

---

## 2. Input fields

### Photos

Send **1 or 2** photos. Zero photos, while a check is on, is HTTP 400.

The field name is not the role of the photo. The tag may be in `AssetImage`, the asset may be in `BarcodeImage`, or one photo may show both. The service decides from the pixels.

When only one photo is sent, the service decides from its content what it shows:

- the asset and a readable tag: checked as usual;
- only a tag close-up, or no asset at all (for example a dark frame): the **asset photo is missing**. `namedescriptionmatch` is `N` (0), `cost_check` is `manual review required`, the catalogue fields, `detectedAsset` and `condition` are null, `imageReadability` is `E`, and `msg` says the asset photo was not provided or is not visible. A tag that was read is still returned;
- the asset but no readable tag: the **tag photo is missing**. The asset checks keep their results, no tag is returned, and `msg` says the tag photo was not provided.

| Input name | Type | Required | What to send |
|---|---|---|---|
| `AssetImage` | file, or base64 string | One of the two photos | JPEG, PNG, GIF, or WEBP. At least 32 bytes |
| `BarcodeImage` | file, or base64 string | The second photo, if the user took one | Same formats |

Both photos together must be at most **1,048,576 bytes (1 MB)**. One photo also cannot be larger than that. A bigger upload is HTTP 400.

### Identity and catalogue scope

| Input name | Type | Required | What it does |
|---|---|---|---|
| `CustomerId` | positive integer | Yes | Which customer's catalogue to search |
| `AssetClassId` | positive integer | No | When sent, catalogue search stays inside this class. The id is copied back |
| `CategoryId` | positive integer | No | When sent, this is the only extra catalogue filter (with customer and class). Subcategory and make/model are **not** filters |
| `AssetClassName`, `CategoryName`, `SubCategoryId`, `SubCategoryName`, `MakeModel`, `MakeModelId`, `Model`, `ModelId` | string or integer | No | Not used as filters. If you send them they are copied back only when this service did not fill that same key. The recommended names win |

### Declared asset

| Input name | Type | Required | What it does |
|---|---|---|---|
| `AssetName` | string | Yes, when the name check is on | The name the user typed |
| `Description` | string | No | The description the user typed. Sent with the name when you have it |
| `AcquisitionCost` or `Cost` | number | Yes, together with the date rule below, when the cost check is on | Declared cost. Whole rupees are fine |
| `AcquisitionDate` | string | See cost rule | `DD-MM-YYYY` or ISO (`2020-06-01`). The response always uses `YYYY-MM-DD` |
| `Currency` | string | No | Example `INR`. If omitted, the customer default is used, otherwise `INR` |

Cost-check rule: when `AcquisitionDateCostMatch` is on, send **at least one** of `AcquisitionCost` / `Cost` or `AcquisitionDate`.

Do not send a tag number for the service to compare. The tag is read from the photos. If you send `TagNumber` it is copied back as `tagnumber` and is not used as the answer. The answer is `finaltagnumber`.

### Screen ids and any other field

Any other non-photo field with a plain value is copied back (within the limits in section 1). The response key is lowercase with underscores and other symbols removed.

| You send | You get back |
|---|---|
| `AssetId` | `assetid` |
| `AssetTaggingDetailID` | `assettaggingdetailid` |
| `CompanyId` | `companyid` |
| `ClassNumber` | `classnumber` |
| `RoomNumber` | `roomnumber` |
| `TaggingAI` | `taggingai` |

`AssetImage` and `BarcodeImage` are never copied back.

---

## 3. Check flags

These exist only on validation. If you send **no flag at all**, every check runs.

If you send **any** flag, `TaggingAI` is required, and a check you omit is off.

| Flag | Type | When true |
|---|---|---|
| `TaggingAI` | boolean | Master switch. `false` with every check off returns 200, echoes the inputs, and does not look at the photos |
| `TagNumberCheck` | boolean | Read the tag from the photos |
| `AssetNameDescriptionMatch` | boolean | Compare `AssetName` (and description) with the photos. `AssetName` is required |
| `AssetMakeModelMatch` | boolean | Search the catalogue and return one recommended row |
| `AcquisitionDateCostMatch` | boolean | Check cost and acquisition date |
| `AssetCondition` | boolean | Return the `condition` object |

Boolean values that are accepted: `true` / `false`, `1` / `0`, `yes` / `no`, `on` / `off`.

| Bad request | HTTP | `error` text |
|---|---|---|
| `TaggingAI` false and any check true | 400 | `PAYLOAD_VALIDATION_FAILED: Request validation failed: : Value error, TaggingAI must be true when any check flag is enabled` |
| `TaggingAI` true and every check false | 400 | `PAYLOAD_VALIDATION_FAILED: Request validation failed: : Value error, At least one check flag must be true when TaggingAI is enabled` |
| Name check on, no `AssetName` | 400 | `PAYLOAD_VALIDATION_FAILED: Request validation failed: : Value error, AssetName is required when AssetNameDescriptionMatch is true` |
| Cost check on, no cost and no date | 400 | `PAYLOAD_VALIDATION_FAILED: Request validation failed: : Value error, AcquisitionCost or AcquisitionDate is required when AcquisitionDateCostMatch is true` |
| Missing or bad `CustomerId` | 400 | `PAYLOAD_VALIDATION_FAILED: Missing or invalid required field: customerid` |
| A check is on and both photos are missing | 400 | `PAYLOAD_VALIDATION_FAILED: At least one of AssetImage or BarcodeImage is required` |

`TaggingAI` false and every check false is **200**. Check result fields are null. Photos are not read.

---

## 4. Output

HTTP 200 means the call was processed. A name mismatch, a cost that needs a person, or a bad date is still HTTP 200. Look at the fields, not only the status code.

`error` is `null` on success. On a validation failure it is one string, `CODE: detail`. There is no separate `http_status` field.

### Fields this service fills

| Field | Type | Possible values | Plain meaning |
|---|---|---|---|
| `request_id` | string | UUID | Id of this call. Use it when reporting a problem |
| `customerid` | number or null | the id you sent | Customer |
| `assetclassid` | number or null | id | Class id. Your id when you sent one |
| `assetclassname` | string or null | text | Class name from the recommended catalogue row |
| `categoryid` | number or null | id | Recommended category. If you sent `CategoryId`, that id is kept and used as the filter |
| `categoryname` | string or null | text | Recommended category name |
| `subcategoryid` | number or null | id | Recommended subcategory id |
| `subcategoryname` | string or null | text | Recommended subcategory name |
| `makemodelid` | number or null | id | Recommended make id |
| `makemodel` | string or null | text | Recommended make name |
| `modelid` | number or null | id | Recommended model id |
| `model` | string or null | text | Recommended model name. Often null when the catalogue row has no model |
| `finaltagnumber` | string or null | digits or text read from the photo | The one tag to show. Barcode text wins. If the barcode could not be decoded, this is the number read off the sticker |
| `finaltagsource` | string or null | `decoded`, `detected`, or null | `decoded` = barcode was decoded. `detected` = read by looking at the sticker. Null = nothing was read |
| `barcodereadability` | string or null | `Y`, `E`, `NA`, or null | `Y` digits were read. `E` a sticker is visible but the digits were not. `NA` no company tag in the photo |
| `barcodeposition` | object | `{"position": "<text>"}` or `{"position": null}` | Always this object. `position` is where the sticker sits, or null |
| `ocrconfidence` | number or null | `0` to `1`, or null | Set only when the tag was read by eye (`finaltagsource` = `detected`). Null when the barcode was decoded |
| `assetname` | string or null | text | The name you sent |
| `description` | string or null | text | The description you sent |
| `detectedAsset` | string or null | text | What the photo shows |
| `detected_description` | string or null | text | Short description from the photo |
| `namedescriptionmatch` | string or null | `Y`, `N`, or null | `Y` the typed name matches the photo. `N` it does not. Null when the name check did not run |
| `namedescriptionmatchpercent` | number or null | `0` to `100` | How close the name was. Null when the check did not run |
| `reasoning` | string or null | one or two sentences | Why the name matched or did not |
| `cost` | number or null | whole rupees | The cost you sent, rounded |
| `acquisitiondate` | string or null | `YYYY-MM-DD` | The date you sent, normalised |
| `currency` | string or null | `INR` or another code | Currency used for the amounts |
| `cost_lower_bound` | number or null | whole rupees | Low end of the market band |
| `cost_upper_bound` | number or null | whole rupees | High end of the market band |
| `cost_acceptance_lower` | number or null | whole rupees | Lowest cost we still accept. Market low ÷ 1.5, rounded. Example: 85000 / 1.5 → `56667` |
| `cost_acceptance_upper` | number or null | whole rupees | Highest cost we still accept. Market high × 1.5, rounded |
| `cost_range` | string or null | `"56667-127500"` | The accepted span, `lower-upper`, whole rupees |
| `cost_check` | string or null | `PASS`, `manual review required`, or null | Never `FAIL`. `PASS` = cost is acceptable or there is nothing to reject. `manual review required` = a person must look (placeholder cost, or cost outside the accepted band). Null = no cost was declared, or the cost check did not run |
| `model_release_year` | number or null | a year, such as `2020` | Year the model was released, from the valuation |
| `acquisition_date_valid` | boolean or null | `true`, `false`, or null | `false` = the date does not fit the model. Null = the date was not checked |
| `acquisition_date_invalid_reason` | string or null | `before_release`, `future_date`, `after_discontinuation`, `invalid_release_year`, or null | Why the date failed |
| `manual_review` | boolean | `true` or `false` | `true` when a person should look. This is `false` when nothing needs a person, including on many error bodies |
| `manual_review_reasons` | array of strings | `[]`, `["cost_check"]`, `["acquisition_date"]`, or both | Why `manual_review` is true |
| `condition` | object or null | see below | Damage and grade. Null when condition was not produced |
| `imageReadability` | string or null | `Y`, `E`, or null | `Y` the asset is visible. `E` the frame is blank, black, or only a tag. Null when the photo step did not set it |
| `suggested_serial_no` | string or null | text | Serial number seen on the asset. This is not the tag number |
| `suggested_user_name` | string or null | text | A person name seen on a card or a note in the photo |
| `msg` | string or null | sentences, or null | Every problem in one string. Null when nothing failed. See the list below |
| `error` | string or null | `null`, or `CODE: detail` | Null on success |

Plus every extra input you sent, under the lowercase key rule in section 2. A key this service already fills is not replaced. Example: a recommended `categoryname` stays the catalogue name even if you also sent `CategoryName`.

### When the name does not match

If `namedescriptionmatch` is `N`, catalogue and cost are not judged. Category, subcategory, make, model, and the cost bands are null. The tag is still read.

### `condition`

Null, or an object. Use `summary` on the screen. `condition_summary` is the same sentence.

| Key | Type | Possible values | Meaning |
|---|---|---|---|
| `summary` | string | one sentence | The damage line for the UI |
| `condition_summary` | string | the same sentence | Same text as `summary` |
| `grade` | string | `Excellent`, `Good`, `Fair`, `Poor`, `Bad` | Overall grade |
| `condition_score` | number | `1`–`10` | Score from the photo (10 = like new) |
| `overall_score` | number | `10`–`100` | The same score times 10 |
| `damage_items` | array | up to 50 objects | Each item can include `location`, `type`, `severity`, `detail` |
| `damage_count` | number | `0` or more | How many damage items |
| `has_damage` | boolean | `true` or `false` | True when `damage_items` is not empty |

### What `msg` can say

Zero or more of these sentences, joined with a space. Null when the list is empty.

| Sentence | When |
|---|---|
| `Tag/barcode photo not provided — only an asset photo was uploaded, so the tag number could not be verified.` | Tag check on, asset photo present, barcode photo missing |
| `Asset photo not provided — only a tag/barcode photo was uploaded, so the asset name, make/model, condition and cost could not be verified.` | An asset-side check on, barcode photo present, asset photo missing |
| `Asset is not visible in uploaded image(s).` | An asset-side check on, and the frame is unusable or no asset was found (not used when only a tag photo was sent) |
| AI name-mismatch reason, or `Asset name/description does not match the uploaded image.` | `namedescriptionmatch` is `N` (uses `reasoning` when present) |
| `Declared acquisition cost {currency} {cost} is outside the expected range {currency} {low} - {high} for this asset.` | Declared cost outside acceptance band |
| `Declared acquisition cost is {cost}, which is not a valid cost.` | Placeholder or unusable cost (0, negative, or a tiny amount) |
| `Acquisition date {acq} predates model release year {year}.` | reason `before_release` |
| `Acquisition date {acq} is in the future.` | reason `future_date` |
| `Acquisition date {acq} is after model was discontinued (end year {end}).` | reason `after_discontinuation` |
| `Model release year is missing or invalid.` | reason `invalid_release_year` |
| `Acquisition date is not valid for this model.` | date is invalid and the reason is none of the above |
| `The uploaded tag/barcode photo could not be read, so the tag number could not be verified. Please retake the tag photo.` | `barcodereadability` is `E` |
| `No company barcode was found in the uploaded image(s).` | `barcodereadability` is `NA` |

A serial or employee-name note is appended when the photo step asks the user to verify it.

### Fields you will not receive

Do not map these. They are not in the validation body:

`pinecone_mode`, `timings_ms`, `llm_usage`, `llm_provider`, `tagnumber` (unless you sent one, in which case it is only an echo), `tagnumbersource`, `detectedtagnumber`, `decodedtagnumber`, `imageAnalysis`, `predicted_cost`, `model_end_year`, `detectedtagnumbermatch`, `subcatmodelmatch`, `makemodelmatch`, `categorymatch`, `subcategorymatch`, `finalverdict`, `recommendedmakemodel`, `recommendedmodel`.

The recommended catalogue row is `categoryname`, `subcategoryname`, `makemodel`, and `model` (and their ids). There is no second “recommended” copy.

---

## 5. HTTP status

Two body shapes exist. Validation failures use the full field list above, with `error` set. The gateway uses a smaller body when it never reached validation.

### Validation body (200, 400, 500, 502 from the service)

Same fields as section 4. `error` is `null` or `CODE: detail`. Inputs you sent are still copied back on a 400, after the body was parsed, except when the JSON body has more than 64 keys (that 400 copies nothing back).

| HTTP | When | Typical `error` |
|---|---|---|
| 200 | Processed, including name mismatch, cost review, and date review | `null` |
| 400 | Bad payload, missing field, image over 1 MB | `PAYLOAD_VALIDATION_FAILED: ...` |
| 400 | Image could not be read | `IMAGE_...` |
| 502 | The photo model failed | `PHASE1_...` |
| 500 | Unexpected server error | `INTERNAL_SERVER_ERROR: Internal server error` |

Image-size example:

`PAYLOAD_VALIDATION_FAILED: Combined image input is 1100006 bytes; the limit is 1048576 bytes (1 MB)`

### Gateway body (the call never reached validation)

```json
{
  "request_id": "uuid",
  "error": "SERVICE_BUSY",
  "detail": "validation-catalogue-recommend is at capacity; retry shortly",
  "timestamp": "2026-12-10T06:50:04+00:00"
}
```

| HTTP | `error` | What to do |
|---|---|---|
| 503 | `SERVICE_BUSY` | Too many calls at once. Retry after the `Retry-After` header (5 seconds) |
| 503 | `SERVICE_UNAVAILABLE` | The service is starting. Retry |
| 504 | `UPSTREAM_TIMEOUT` | No answer within 220 seconds |
| 413 | `PAYLOAD_TOO_LARGE` | The raw HTTP body is over about 26 MB. The 1 MB photo rule is the one you should hit first |
| 499 | no JSON body | The client disconnected while uploading |

---

## 6. Example

```http
POST /api/validation_catalogue HTTP/1.1
Content-Type: multipart/form-data
```

| Part | Example |
|---|---|
| `CustomerId` | `1063` |
| `AssetClassId` | `1002` |
| `AssetId` | `1000001` |
| `AssetTaggingDetailID` | `2000001` |
| `AssetName` | `Dell laptop` |
| `Description` | `Dell laptop` |
| `AcquisitionDate` | `01-06-2020` |
| `AcquisitionCost` | `105000` |
| `Currency` | `INR` |
| `TaggingAI` | `true` |
| `TagNumberCheck` | `true` |
| `AssetNameDescriptionMatch` | `true` |
| `AssetMakeModelMatch` | `true` |
| `AcquisitionDateCostMatch` | `true` |
| `AssetCondition` | `true` |
| `AssetImage` | the photo file |
| `BarcodeImage` | second photo, only if the user took one |

A successful body looks like this. Values depend on the photos. Nulls are normal when a check did not run or the catalogue had no row.

```json
{
  "request_id": "bf3793bc-1c2e-4e0a-9c1a-6e0a0b0c0d0e",
  "customerid": 1063,
  "assetclassid": 1002,
  "assetclassname": "IT EQUIPMENT",
  "categoryid": 12,
  "categoryname": "LAPTOP",
  "subcategoryid": 40,
  "subcategoryname": "NOTEBOOK",
  "makemodelid": 88,
  "makemodel": "DELL",
  "modelid": null,
  "model": null,
  "finaltagnumber": "10000777",
  "finaltagsource": "decoded",
  "barcodereadability": "Y",
  "barcodeposition": { "position": "underside" },
  "ocrconfidence": null,
  "assetname": "Dell laptop",
  "description": "Dell laptop",
  "detectedAsset": "Dell laptop",
  "detected_description": "Black laptop, lid closed",
  "namedescriptionmatch": "Y",
  "namedescriptionmatchpercent": 95,
  "reasoning": "The photo shows a Dell laptop.",
  "cost": 105000,
  "acquisitiondate": "2020-06-01",
  "currency": "INR",
  "cost_lower_bound": 65000,
  "cost_upper_bound": 85000,
  "cost_acceptance_lower": 43333,
  "cost_acceptance_upper": 127500,
  "cost_range": "43333-127500",
  "cost_check": "PASS",
  "model_release_year": 2020,
  "acquisition_date_valid": true,
  "acquisition_date_invalid_reason": null,
  "manual_review": false,
  "manual_review_reasons": [],
  "condition": {
    "grade": "Good",
    "condition_score": 8,
    "overall_score": 80,
    "summary": "Light wear on the lid. No cracks.",
    "condition_summary": "Light wear on the lid. No cracks.",
    "damage_items": [],
    "damage_count": 0,
    "has_damage": false
  },
  "imageReadability": "Y",
  "suggested_serial_no": "SN0000001",
  "suggested_user_name": null,
  "error": null,
  "msg": null,
  "assetid": 1000001,
  "assettaggingdetailid": 2000001,
  "taggingai": true
}
```

---

## 7. Additional asset (only if you call it)

`POST /api/additional_asset`

This route is **not** the tagging screen. Both photos are required. Check flags are ignored. Name, cost, and date are ignored.

This route always returns the integration body, error responses included, the same as validation. You do not need a special header. If you still send the header `X-Response-Format`, the query `?response_format=`, or a `ResponseFormat` field, it is accepted and ignored.

It returns the same master fields and the same tag fields as validation: `finaltagnumber`, `finaltagsource`, `barcodereadability`, `barcodeposition`, `ocrconfidence`, and `imageReadability`. The market band is `cost_lower_bound` and `cost_upper_bound`. `cost_range` is null. Non-photo inputs are copied back the same way as validation.

It does not return `tagnumbersource`, `imageAnalysis`, `model_end_year`, `predicted_cost`, `cost_reasoning`, `valuation_confidence`, `llm_provider`, `timings_ms`, `llm_usage`, `namedescriptionmatch`, `cost_check`, `acquisitiondate`, `assetname`, or `manual_review`. `cost_acceptance_lower` and `cost_acceptance_upper` are null.
