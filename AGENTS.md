# Finvestige project instructions

- Keep the application in real-data-only mode. Do not reintroduce sample prices or a demo mode.
- Every project change must update all three documents together:
  - docs/FolioLab_기획서.md
  - docs/FolioLab_기능기술명세서.md
  - docs/FolioLab_PRD.md
- Update each document's version, modification date and change history. Keep implementation status and acceptance criteria consistent; distinguish code implementation from real-provider verification.
- If a change has no functional impact on a document, record that assessment in its change history.
- Keep the saved user-facing copies of these three documents synchronized with repository copies when the file service is available.
- Never commit .env, credentials, data/, user price uploads, saved analyses, virtual environments or logs. Keep .env.example empty of credentials.
- Keep the server local to 127.0.0.1. Publishing source does not authorize deploying a public website.
- Run relevant existing checks for code changes. Do not claim live data or paid AI calls were verified unless they actually were.

- Public product name is Finvestige (Fintech + Investment). Preserve existing storage keys and internal identifiers when changing branding.
- All new pages must reuse static/theme.css and the landing site-header/brand/navigation/button/card conventions. Investment tools additionally reuse static/investment.css. Do not introduce a separate visual theme.
- Login success returns to the landing route /.
