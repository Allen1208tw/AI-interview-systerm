# Goal 5: GitHub-assisted initial analysis

## Current product scope (2026-08-09)

Version one has one member-facing workflow: select a job and use **開始分析** to
run the initial resume-to-job comparison. A separately visible formal match,
preflight screen, progress stages, and comparison-history UI are not part of
this architecture.

Members may select any number of connected GitHub repositories before starting
the analysis. The system resolves each selection to an immutable commit and safe
file paths. Public repository source may be supplied to the analysis; private
repositories contribute local structural facts only.

## Evidence boundary

- The result displays each repository, resolved commit, and file paths used.
- The same metadata trace is stored with the analysis record.
- No repository source bytes, GitHub token, or private source content is stored
  in that trace or exposed in the UI.
- A repository that cannot be read stops the analysis and explains the issue.

## Acceptance criteria

- A member can connect GitHub through the frontend and select repositories.
- **開始分析** includes the selected repository evidence with the resume and job
  content.
- The returned result identifies the repository and files that contributed to
  the analysis.
