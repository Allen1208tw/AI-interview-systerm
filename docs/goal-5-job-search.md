# Goal 5: Job search and initial analysis

## Current product scope (2026-08-09)

A member searches 1111 with their own query, such as `Python`. The system keeps
requesting source pages until the first empty source page and returns every
listing received from the source. It does not add a second internal role or
category filter. The frontend presents those returned listings ten at a time.

After the member selects a job, the existing **開始分析** action runs the initial
resume-to-job comparison. It is the only analysis entry point in this flow.

## Acceptance criteria

- A signed-in member can search, inspect, select, or paste a job.
- Searches continue until the provider returns an empty page; frontend paging is
  client-side and shows ten results per page.
- **開始分析** requires a selected job and an uploaded resume version.
- The result shows score, matched and missing skills, evidence, and improvement
  suggestions.
- Source failures are shown as information issues and do not silently become an
  empty successful result.
