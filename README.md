# 📓 Notebook Clone (NotebookLM-style app)

Upload sources, chat with citations, and generate study material. Built with Streamlit.
Works **without any API key** (basic offline mode). Add a free **Groq** key for real AI answers.

## Features
| NotebookLM feature | Here |
|---|---|
| Sources: PDF, DOCX, TXT/MD/CSV/HTML, website, YouTube, pasted text | Yes |
| Tick/untick sources, delete sources | Yes |
| Chat grounded in your sources, with [1] [2] citations + cited passages | Yes |
| Notebook guide (summary, topics, suggested questions) | Yes |
| Briefing Doc, Study Guide, FAQ, Timeline | Yes |
| Mind Map (diagram + outline) | Yes |
| Flashcards (flip cards), Quiz (scored) | Yes |
| Audio Overview (2-host podcast script + MP3) | Yes (MP3 needs internet) |
| Notes (write, save answers, export, turn into a source) | Yes |
| Save / load whole notebook as JSON | Yes |
| Customize Studio output with instructions | Yes |

Not included: OCR for scanned PDFs, Google Drive import, sharing/collaboration, accounts.

## Run locally
```bash
python -m venv .venv
.venv\Scripts\activate        # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
streamlit run app.py
```
Optional Groq key: paste it in the sidebar (AI settings), or copy
`.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and put your key there.

## Push to GitHub
```bash
git init
git add .
git commit -m "NotebookLM clone"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/notebook-clone.git
git push -u origin main
```
Create the empty repo first on github.com (New repository, no README). `.gitignore` already keeps your secrets out.

## Deploy on Streamlit Community Cloud
1. share.streamlit.io, New app, pick your repo, branch `main`, file `app.py`.
2. Advanced settings, Secrets: `GROQ_API_KEY = "gsk_..."` (optional).
3. Deploy.

## Notes
- Cloud servers forget data on restart: use **Save notebook** to download your work.
- YouTube often blocks cloud servers, so transcripts may fail when deployed (they usually work locally).
- Run tests: `pip install pytest reportlab` then `python -m pytest tests -q`
