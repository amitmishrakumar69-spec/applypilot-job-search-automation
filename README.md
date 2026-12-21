# ApplyPilot — Job Search Automation & Application Tracker

A local Python dashboard for people who want to automate job discovery, avoid duplicate applications and keep a private record of their search. Built by [Amit Mishra](https://github.com/amitmishrakumar69-spec).

[Project page](https://amitmishrakumar69-spec.github.io/applypilot-job-search-automation/) · [Report an issue](https://github.com/amitmishrakumar69-spec/applypilot-job-search-automation/issues) · [MIT license](LICENSE)

**Does ApplyPilot auto-apply?** You review each listing and submit on the employer’s site. ApplyPilot automates discovery, keyword ranking and tracking. It never logs in to recruiting sites, sends a résumé or submits applications.

![ApplyPilot dashboard showing sample applications, job filters and employer board controls](docs/dashboard.png)

## Run locally

Requires Python 3.10+ on macOS or Linux. No paid API, account, or third-party package is required. Windows users can try WSL with manual scans. Native Windows is unsupported.

```bash
git clone https://github.com/amitmishrakumar69-spec/applypilot-job-search-automation.git
cd applypilot-job-search-automation
python3 -m unittest -v
python3 dashboard.py
```

Alternatively, download the ZIP from GitHub, extract it and run the last two commands inside the extracted folder. Open http://127.0.0.1:8787 if the browser doesn't open. Stop with Control+C.

## Try it in five minutes

1. Open **Search preferences**. Pick job title keywords, location terms and skills. For example, use "data analyst, BI analyst", "remote, London" and "SQL, Excel, Tableau". Save and rescan. Default titles focus on software testing, with all locations included.
2. Click **Scan boards now** to check the configured employer feeds. A failed feed keeps its previous results. Inspect scan.txt for coverage. A successful rescan can move jobs outside your new filters to Closed.
3. Filter the queue and open a listing. The score is the percentage of your skill keywords found in the title and description. It is a sorting aid, not an ATS score.
4. Mark a job Pending while preparing. After the employer confirms submission, mark Applied. Select any status to see its records. Restore returns a record to New.
5. Optionally add a posting from another site using its original HTTPS link. Known tracking parameters are removed for duplicate checks. Cross-site reposts can still appear.
6. On macOS, schedule employer checks for 8 am, 1 pm and 7 pm local time or check local email files every 15 minutes. Stop schedules before moving the app. Background runs need a logged-in Mac with access to Python and the project directory. Manual scans work independently.

## Sources and limits

Edit boards.txt with one provider and board slug per line. Public feed adapters support [Greenhouse](https://docs.greenhouse.io/job-board.html), [Lever](https://github.com/lever/postings-api) and [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api). Check the employer's terms before adding sources. The example list is a starting point. It can change, and providers may limit requests. LinkedIn, Naukri and other portal buttons are browser shortcuts.

## Privacy and storage

- Data lives in ~/.applypilot-job-search-automation-community, outside the repository. Use a separate OS account on shared machines. Files are local and unencrypted. Do not expose the loopback dashboard to the internet.
- Optional email import reads selected direct links from .eml files in ~/.applypilot-job-search-automation-community/EmailAlerts. The app never connects to an inbox. Subjects and job URLs may contain private data. Check all links and receipt matches. Files over 5 MB and many redirection links are skipped.
- Optional email drafts use ~/.applypilot-job-search-automation-community/resume.pdf. Edit the placeholder signature and review before sending. On Linux, open the generated file from the displayed path.
- Automatic database snapshots keep up to 14 dates. Manual snapshots are retained until removed. They do not back up your email files, settings or résumé.
- If Python on macOS reports a certificate error, use Install Certificates.command from the matching python.org installation. Keep certificate checks enabled.

## Quality and contributions

Run the offline unittest suite above. It covers configurable filters, URL deduplication, email parsing, HTML escaping, invalid links, board failures and backup integrity. The UI lives in dashboard.py, data processing in jobs.py, local mail parsing in inbox3.py and scheduling in control31.py.

Bug reports are welcome. Include the OS, Python version, steps, expected behaviour and an example with fictional details. Never attach private emails, application databases, PDFs or credentials. The repository uses an allowlist in .gitignore. Add new source filenames there before submitting a pull request.
