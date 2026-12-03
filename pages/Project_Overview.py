from base64 import b64encode
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def image_src(filename):
    return "data:image/jpeg;base64," + b64encode((ASSETS / filename).read_bytes()).decode("ascii")


st.set_page_config(page_title="Project Overview · SEBI Circular Tracker", layout="wide", initial_sidebar_state="collapsed")
st.html(ASSETS / "overview.css")
st.html(
    f"""
    <main class="overview">
      <nav class="ov-nav" aria-label="Project overview">
        <a class="ov-brand" href="./Project_Overview">SEBI Circular Tracker</a>
        <div><a href="#architecture">Architecture</a><a href="#stack">Tech stack</a><a href="#evaluation">Evaluation</a></div>
        <a class="ov-nav-action" href="./" target="_self">Open tracker</a>
      </nav>

      <section class="ov-hero" aria-labelledby="ov-title">
        <div class="ov-hero-copy">
          <p class="ov-kicker">REGULATORY RESEARCH · APPLIED AI</p>
          <h1 id="ov-title">Find the rule.<br><em>Read the evidence.</em></h1>
          <p>Ask what changed in a SEBI circular and see the original PDF pages behind the answer.
             An independent project for researching Indian securities regulations.</p>
          <div class="ov-actions">
            <a class="ov-primary" href="./" target="_self">Open the tracker</a>
            <a class="ov-secondary" href="#architecture">Explore the architecture</a>
          </div>
        </div>
        <figure class="ov-hero-image">
          <img src="{image_src('bombay-stock-exchange.jpg')}" alt="Bombay Stock Exchange building in Mumbai">
          <figcaption>Bombay Stock Exchange · Mumbai</figcaption>
        </figure>
      </section>

      <section id="architecture" class="ov-section" aria-labelledby="ov-architecture">
        <div class="ov-section-head">
          <h2 id="ov-architecture">From question to cited answer</h2>
          <p>Retrieval-augmented generation (RAG) gives the language model the relevant
             circular passages before it writes.</p>
        </div>
        <ol class="ov-flow" aria-label="AI request flow">
          <li><span>Input</span><strong>Ask in Streamlit</strong><p>Choose bundled PDFs or search SEBI online.</p></li>
          <li><span>Retrieval</span><strong>Find official circulars</strong><p>Rank catalog entries and use Tavily when more evidence is needed.</p></li>
          <li><span>Generation</span><strong>Read and explain</strong><p>pypdf preserves page numbers. Groq runs GPT-OSS 20B over the selected excerpts.</p></li>
          <li><span>Validation</span><strong>Show cited evidence</strong><p>Check that the cited source IDs came from retrieval and link to the PDFs.</p></li>
        </ol>
        <div class="ov-branches">
          <div><strong>Circular updates</strong><p>Official SEBI RSS → SQLite catalog → Recent circulars and verified references.</p></div>
          <div><strong>Repeat questions</strong><p>A 15-minute session cache reuses successful answers and their evidence. Refresh sources runs a new search.</p></div>
        </div>
      </section>

      <section class="ov-example" aria-labelledby="ov-example">
        <figure>
          <img src="{image_src('national-stock-exchange.jpg')}" alt="National Stock Exchange building in Mumbai">
          <figcaption>National Stock Exchange · Mumbai</figcaption>
        </figure>
        <div>
          <p class="ov-kicker">SOCIAL STOCK EXCHANGE EXAMPLE</p>
          <h2 id="ov-example">₹10,000 to ₹1,000</h2>
          <p>The 2025 amendment reduced the minimum application size for subscribing to
             Zero Coupon Zero Principal Instruments. Compare the two source pages.</p>
          <ul>
            <li><a href="https://www.sebi.gov.in/sebi_data/attachdocs/jan-2024/1704109290226.pdf#page=3">Earlier circular · page 3</a></li>
            <li><a href="https://www.sebi.gov.in/sebi_data/attachdocs/mar-2025/1742385740329.pdf#page=1">March 2025 amendment · page 1</a></li>
          </ul>
          <a class="ov-inline" href="./" target="_self">Open the tracker and select Try the demo</a>
        </div>
      </section>

      <section id="stack" class="ov-section" aria-labelledby="ov-stack">
        <div class="ov-section-head"><h2 id="ov-stack">Technology and model</h2></div>
        <div class="ov-stack">
          <article><h3>Application</h3><p><strong>Python &amp; Streamlit</strong> run the question form, comparison view, and evaluation scorecard.</p></article>
          <article><h3>Document retrieval</h3><p><strong>Tavily Search API</strong> discovers candidate links. <strong>HTTPX &amp; pypdf</strong> fetch approved SEBI PDFs and extract passages.</p></article>
          <article><h3>Storage</h3><p><strong>SQLite</strong> stores circular metadata and links between amendments. <strong>Streamlit session state</strong> holds the short-lived answer cache.</p></article>
          <article><h3>Model and training</h3><p><strong>GPT-OSS 20B via Groq API</strong> is a pretrained model. This project uses RAG, structured prompts, and validation at inference time. Fine-tuning was explored in the design and has not been run.</p></article>
        </div>
      </section>

      <section id="evaluation" class="ov-section ov-evaluation" aria-labelledby="ov-eval">
        <div class="ov-section-head">
          <h2 id="ov-eval">What the evaluation found</h2>
          <p>A 10-question check across investment advisers, research analysts, and listed-company disclosure requirements.</p>
        </div>
        <dl class="ov-metrics">
          <div><dt>Right document</dt><dd>7/9</dd></div>
          <div><dt>Expected page cited</dt><dd>7/9</dd></div>
          <div><dt>Answer checks passed</dt><dd>7/10</dd></div>
        </dl>
        <p>Two questions missed the relevant amendment. One answer cited the right page but
           described the rule too broadly. The answer score includes one expected abstention.</p>
        <a class="ov-inline" href="./#evaluation-results" target="_self">Read the evaluation scorecard</a>
      </section>

      <footer class="ov-footer">
        <span>Independent research and portfolio project</span>
        <span>Photos resized and cropped for display:
          <a href="https://commons.wikimedia.org/wiki/File:BSE_-_Bombay_Stock_Exchange_Building.jpg">BSE by Niyantha Shekhar</a>
          (<a href="https://creativecommons.org/licenses/by/2.0/">CC BY 2.0</a>) ·
          <a href="https://commons.wikimedia.org/wiki/File:National_Stock_Exchange.jpg">NSE by 312user</a>
          (<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>).
        </span>
      </footer>
    </main>
    """
)
