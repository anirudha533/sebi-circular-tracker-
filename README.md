# SEBI Circular Tracker

An independent Streamlit app for finding changes in official Securities and Exchange Board of India (SEBI) circulars. It shows the answer alongside the PDF passages and page links so you can verify it yourself.

## Run locally

From the repository folder, create a virtual environment and install the dependencies. Python 3.11 or later is recommended for a new setup.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Open the local URL printed by Streamlit and select **Try the demo**. It shows the verified reduction in minimum application size from ₹10,000 to ₹1,000 using page 3 of the bundled 2023 circular and page 1 of the 2025 amendment. The demo reads these PDFs locally and works without API keys. [2023 circular, page 3](https://www.sebi.gov.in/sebi_data/attachdocs/jan-2024/1704109290226.pdf#page=3) · [2025 amendment, page 1](https://www.sebi.gov.in/sebi_data/attachdocs/mar-2025/1742385740329.pdf#page=1)

Select **Project overview** for the landing page with the AI pipeline, model and API details, and evaluation summary. The stock exchange photos are credited with their Creative Commons licenses in the page footer.

For live questions, copy the example settings file.

```sh
cp .env.example .env
```

Fill in `GROQ_API_KEY` and `TAVILY_API_KEY` in `.env`. Local questions use Groq for generation. Online questions may also use Tavily for source discovery. Git ignores `.env`. [Groq API keys](https://console.groq.com/keys) · [Tavily dashboard](https://app.tavily.com/)

## How it works

```mermaid
flowchart TD
    UI["Streamlit question form"] --> Mode{"Search mode"}
    Mode -->|Local| Local["Search bundled PDFs"]
    Mode -->|Online| Cache{"Fresh answer in session cache?"}
    Cache -->|Yes| Result["Answer and official PDF page links"]
    Cache -->|No| Catalog["Rank known sources and SQLite catalog"]
    Catalog -->|More evidence needed| Search["Tavily finds official SEBI links"]
    Catalog --> Extract["Python extracts PDF passages and page numbers"]
    Search --> Extract
    Local --> Extract
    Extract --> Groq["Groq drafts an answer from the evidence"]
    Groq --> Check["Validate cited source IDs"]
    Check --> Result
    RSS["Official SEBI RSS feed"] --> SQLite["SQLite catalog"]
    SQLite --> Catalog
    SQLite --> Recent["Recent circulars and linked amendments"]
```

Online answers can be reused for 15 minutes within a Streamlit session. **Refresh sources** requests a fresh search. SQLite stores circular metadata and verified links between documents. PDFs retrieved online are read on demand. The tracker checks the feed periodically while the Streamlit session is active. For a manual check, run `.venv/bin/python track_circulars.py`.

## Evaluation

The first three live checks improved from **1/3 to 3/3** after retrieval changes. On a broader 10-question set, the tracker found the expected document in **7/9** answerable cases, cited the expected page in **7/9**, and passed **7/10** answer checks, including one expected abstention. The scorecard documents where search missed an amendment and where an answer was too broad despite citing the expected page. [Evaluation results](evaluation_report.md)

```sh
.venv/bin/python evaluate_sebi.py
.venv/bin/python evaluate_online.py --limit 5
```

The checks above use live APIs. The built-in demo works independently. Citation validation confirms that a cited page came from retrieval. Whether a passage supports every claim requires checking the underlying text.
