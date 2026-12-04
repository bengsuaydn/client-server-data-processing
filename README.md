# Modular Client–Server Data Processing System

This project accepts a job from a client, transfers its input file over TCP, processes the job in a separate RPC Worker process, exposes the result through a REST API, and makes the JSON report available for download over TCP.

## Architecture diagram

![Architecture diagram showing the system components and communication paths](docs/architecture.svg)

The REST API, TCP file transfer listener, and WebSocket monitor run in the same API Server process and share the same in-memory Job Registry. The RPC Worker runs as a separate process, reads job files from the shared `DATA_DIR`, and writes reports to the corresponding job directory.

## UML class diagram

![UML class diagram showing implemented classes and their relationships](docs/class-diagram.svg)

Job records are represented as dictionaries, while REST endpoints and processing functions are defined at module level. The diagram shows the relationships between the implemented modules without introducing classes that do not exist in the code.

## Requirements

-   Python 3.12 or a compatible Python 3 release
-   `Flask` (REST API)
-   `websockets` (WebSocket monitor)

From the project root, activate the existing virtual environment and install dependencies:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

If you need to create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Starting the services

Run each command from the project root in a separate terminal. Start the RPC Worker first:

```bash
python -m server.rpc_worker
```

Then start the REST API and TCP file transfer listeners. Both listeners run in the same API Server process and use the same Job Registry instance:

```bash
python -m server.api_server
```

By default, the services listen on the local machine. Use `--host` to change the bind address for the API, TCP file transfer, and WebSocket listeners:

```bash
python -m server.api_server --host 0.0.0.0
```

The `--host` option does not change ports. See the `API_PORT`, `FILE_PORT`, and `WEBSOCKET_PORT` settings below to change them.

Default addresses:

Service

Default address

REST API

`127.0.0.1:5000`

TCP file transfer

`127.0.0.1:5001`

RPC Worker

`127.0.0.1:5002`

WebSocket monitor

`127.0.0.1:5003`

Open the browser monitor at [http://127.0.0.1:5000/monitor](http://127.0.0.1:5000/monitor).

The monitor displays jobs and their status in real time, updates the active, completed, and failed job counts, and shows the result or error for finished jobs. It is read-only.

Stop each server with `Ctrl+C` in its terminal.

## Running a TXT job with the client

List the supported operations:

```bash
python -m client.client operations
```

Create a TXT job. The local filename passed with `--file` is registered with the API:

```bash
python -m client.client create --operation text_report --file ./example_inputs/sample_txt.txt
```

Replace `JOB_ID` in the following commands with the `job_id` returned by the create command:

```bash
python -m client.client upload JOB_ID ./example_inputs/sample_txt.txt
python -m client.client run JOB_ID
python -m client.client status JOB_ID
python -m client.client result JOB_ID
python -m client.client download JOB_ID text_report.json --output ./download/text_report.json
```

The `run` command sends an empty HTTP POST request. Processing starts in the background. If the result is not ready, `result` returns HTTP 202 with the `PROCESSING` status; query it again after a short wait.

## Running a CSV job with the client

```bash
python -m client.client create --operation csv_summary --file ./example_inputs/sample_csv.csv
python -m client.client upload JOB_ID ./example_inputs/sample_csv.csv
python -m client.client run JOB_ID
python -m client.client result JOB_ID
python -m client.client download JOB_ID csv_summary.json --output ./download/csv_summary.json
```

The TXT operation produces `character_count`, `word_count`, and `line_count`. The CSV operation produces `data_row_count` and, for each column, either a numeric summary or `non_empty_count`.

## REST endpoints

Method and path

Purpose

`GET /api/operations`

Lists the allowed operations

`POST /api/jobs`

Creates a job with a body such as `{"operation":"text_report","filename":"sample_txt.txt"}`

`POST /api/jobs/{job_id}/run`

Starts a READY job once using an empty request body; returns HTTP 202

`GET /api/jobs/{job_id}`

Returns the job status

`GET /api/jobs/{job_id}/result`

Returns the result or a structured error based on the job status

Errors use the form `{"error":{"code":"...","message":"..."}}`. Unknown jobs return 404, invalid job states return 409, and processing errors return 422.

## TCP and RPC messages

Control messages use a 4-byte unsigned big-endian length header followed by a UTF-8 JSON body. The body size declared by the header is limited to 64 KiB. For TCP uploads, the JSON header is followed by the declared number of raw file bytes. For downloads, the JSON response header is followed by the raw report bytes.

An upload header contains `action="UPLOAD"`, `job_id`, `filename`, `size`, and `sha256`. A download request contains `action="DOWNLOAD"`, `job_id`, and `report_filename`. Worker RPC messages use the same length-prefixed JSON framing.

## Configuration and runtime data

Settings are defined as constants in `server/config.py`. The API Server's `--host` option overrides the bind address for the API, TCP file transfer, and WebSocket listeners:

Setting

Default

Purpose

`HOST`

`127.0.0.1`

Default local bind address; overridden for API Server listeners by `--host`

`API_PORT`

`5000`

REST API port

`FILE_PORT`

`5001`

TCP file transfer port

`WEBSOCKET_PORT`

`5003`

Read-only live monitor port

`WEBSOCKET_ORIGINS`

Localhost and 127.0.0.1 API origins

Allowed browser origins for the WebSocket handshake

`RPC_HOST`

`HOST`

RPC Worker bind address and API connection address

`RPC_PORT`

`5002`

RPC port

`SERVER_HOST`

`127.0.0.1`

Server address used by the Python client

`DATA_DIR`

`data/` in the project directory

Runtime directory for inputs, reports, and logs

`SOCKET_TIMEOUT`

`10` seconds

TCP socket timeout

Input files are limited to 10 MiB and must use the `.txt` or `.csv` extension required by their operation. Uploads are verified using SHA-256. Job records are held in the API process memory and are cleared when the server restarts. Input and report files are stored in `DATA_DIR/jobs/{job_id}/`. The API log is `server.log`; the Worker log is `worker.log`.

## Manual end-to-end verification

Verify the application manually with the sample input files. This procedure exercises the client, REST API, TCP file transfer, RPC Worker, report download, and WebSocket monitor; it does not run the automated test suite.

1.  From the project root, activate the virtual environment and install the requirements:
    
    ```bash
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    ```
    
2.  In separate terminals, start the RPC Worker and API Server. Keep both running:
    
    ```bash
    python -m server.rpc_worker
    ```
    
3.  In a third terminal, list available operations and create a TXT job:
    
    ```bash
    python -m client.client operations
    python -m client.client create --operation text_report --file ./example_inputs/sample_txt.txt
    ```
    
    Copy the returned `job_id` and use it in place of `TXT_JOB_ID` below:
    
    ```bash
    python -m client.client upload TXT_JOB_ID ./example_inputs/sample_txt.txt
    python -m client.client run TXT_JOB_ID
    python -m client.client status TXT_JOB_ID
    python -m client.client result TXT_JOB_ID
    python -m client.client download TXT_JOB_ID text_report.json --output ./download/text_report.json
    ```
    
4.  Repeat the same flow for the sample CSV, using the new job ID returned for this job:
    
    ```bash
    python -m client.client create --operation csv_summary --file ./example_inputs/sample_csv.csv
    python -m client.client upload CSV_JOB_ID ./example_inputs/sample_csv.csv
    python -m client.client run CSV_JOB_ID
    python -m client.client status CSV_JOB_ID
    python -m client.client result CSV_JOB_ID
    python -m client.client download CSV_JOB_ID csv_summary.json --output ./download/csv_summary.json
    ```
    

Replace `CSV_JOB_ID` with that job's actual ID. Processing runs in the background, so if `result` reports `PROCESSING`, wait a few seconds and run it again. Confirm that both jobs reach `COMPLETED` and that both JSON reports are downloaded.

5.  Open [http://127.0.0.1:5000/monitor](http://127.0.0.1:5000/monitor) and confirm that both jobs appear as completed. Stop the Worker and API Server with `Ctrl+C` in their terminals when finished.

## Project limitations

The Job Registry is held in memory; there is no persistent database. By default, services listen only on the local machine. The WebSocket monitor is read-only; job creation and status changes go through the REST and TCP workflows.

### Use of AI

I used AI for testing and monitoring. I also got help from AI to spot syntax errors in the code.