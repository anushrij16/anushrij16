# Portfolio Implementation Status

## Phase 2 — Resume Comparison

The supplied public inventory contains nine repositories. MausamIQ directly matches the resume. DevPilot AI, AI Gesture Mouse, Smart Todo List, CGPA Calculator, Expense Tracker, and AutoPilot AI expand the portfolio beyond it. Mausam Website needs a source comparison with MausamIQ before it is presented as a separate featured project. DevPilot2-AI has no default branch in the export and appears only in the collapsed public inventory.

No matching repository for eDOC, VeriMetrix, NovaCart, RSNA Knee Abnormality Detection, or NeuroLearn AI appears in the export. Keep eDOC, VeriMetrix, NovaCart, and RSNA available as resume context. Confirm public links, team attribution, and implementation before adding them as project entries. Confirm eDOC contributions explicitly and require evidence for any RSNA metrics or clinical claims.

TypeScript, PowerShell, and Dockerfile classification are additional signals. The snapshot renderer retains repository names alongside these signals. The evidence is limited to GitHub classification.

## Phase 3 — Profile Design

The profile uses local navy, cyan, and purple SVG assets, a finite-loop GIF with a complete first frame, accessible image alternatives, and a LinkedIn badge directly beneath the introduction. The README uses GitHub Markdown and supported HTML, with a single-column reading order. Project counts and language distribution are derived locally. The streak section links to the public contribution calendar until verified streak data is available.

## Phase 4 — Local Implementation

The profile draft, template, editable JSON configuration, local assets, and snapshot renderer are staged in this folder. From the workspace root, run:

    python anushrij16/scripts/render_snapshot.py repositories.json

The renderer reads the supplied export, regenerates marked regions, and preserves prose between those regions. Config files control bio, education, skills, credentials, featured projects, project overrides, and optional verified streak totals. The inventory stays outside the proposed profile repository. The profile README itself contains the generated public summaries.

The public profile repository is absent from the supplied export. Before deployment, perform a direct lookup. If it exists, fetch and review its README, then propose a merge that preserves its existing content. A README without the expected markers is rejected by the local renderer.

## Phase 5 — Public Project Discovery

The updater follows GitHub REST pagination and checks public visibility and ownership. It rebuilds the active directory from each complete inventory. Stable repository IDs in the generated evidence file preserve project overrides and featured selections after a rename observed across successful runs. Deleted, private, archived, forked, empty, and profile repositories are excluded from the active directory by default. A repository becomes eligible when its default branch has meaningful project files. Configured inclusions and exclusions apply to public repositories. Current metadata and technology evidence inform categories, while each project appears once in the directory.

## Phase 6 — Technology Evidence

The detector checks GitHub language data, selected tracked manifests and configuration, and imports in sampled project source. The evidence file records the repository, technology, evidence type, and relevant path. It contains no file contents. Scans skip known generated files, lockfiles, vendor and example directories, symlinks, and submodules. Unchanged trees reuse prior evidence. Changing detector rules invalidates the cache.

The README keeps the resume and confirmed skills in config/skills.json. Add skills learned outside GitHub to that file. Repository-derived labels appear separately, grouped by category and attributed to their source projects. Supported technologies receive local SVG badges, and text labels remain available for every detected technology. Detection is best effort. The first scan reads at most 32 eligible manifests and 18 eligible source files per repository, each up to 96 KB. Unknown libraries require a detection rule.

## Phase 7 — Profile Refresh Workflow

The profile job runs every six hours at minute 17 UTC and can run on demand or when relevant configuration changes land on the default branch. GitHub may delay scheduled runs. REST calls use bounded retries and honor rate-limit headers within the retry budget. Incomplete scans and invalid README markers stop before publication. The project updater changes only the skills, featured projects, directory, statistics, and language sections. The workflow stages only README.md and its two generated evidence and badge files.

Both workflows use the same concurrency group, checkout at a pinned commit, and use the built-in token for generated-file commits. A regular, non-force push fails if the default branch advances unexpectedly. GitHub may replace an older pending run in the shared concurrency group. Re-dispatch a replaced run if needed.

## Phase 8 — Contribution Animation and LinkedIn

The daily contribution job reads the unauthenticated public GitHub calendar and validates its dates before generating dark and light SVGs and streak data. It renders GitHub's published activity levels and does not create contribution data. The longest streak is limited to the displayed rolling calendar. If the source markup changes or the data is incomplete, the job preserves the last published output. The README uses its existing text fallback until the first successful run writes both assets.

Both refresh commands validate the original LinkedIn badge and contact link against the supplied URL. The banner and introduction files were preserved. Live LinkedIn loading and the appearance of GitHub's served animation still need a browser check.

## Refresh and Testing

From this folder with Python 3.11 or later:

    python -m unittest discover -s tests -v
    python scripts/update_profile.py
    python scripts/update_contributions.py

The project command accepts an existing GH_TOKEN or GITHUB_TOKEN from the environment for authenticated API limits. It also supports unauthenticated requests, which have a substantially lower request limit. The contribution command sends no token. Both commands write local files only. Review changes before any deployment. The snapshot renderer remains available for rebuilding the original offline draft.

After deployment approval, use Actions — Update public profile — Run workflow, selecting the default branch. Run Actions — Update contribution animation separately. The workflow commits only changed generated files. Repository settings and branch rules must allow the workflow token to push those files.

Twelve local tests passed using fixture HTML and mocked GitHub API responses. Both workflow YAML files were parsed, and their triggers, permissions, concurrency, staged paths, and Bash syntax were verified locally. This workspace blocks live GitHub API and calendar access, so no hosted runs or live contribution data were verified.

## Phase 9 — Documentation and Security Review

The README was reconciled against the supplied public export and resume. It includes 42 skill labels, the supplied education details, five achievements, four certifications, both LinkedIn links, and nine unique directory entries. The README snapshot is reproducible and all referenced local assets opened successfully.

REPOSITORY_REVIEW.md records documentation proposals for all nine projects, the placement shortlist, and the local security review. Seven repositories have blank descriptions. The export does not establish README or topic status. Current GitHub API access remains blocked, so individual attribution, project contents, remote dependency and history scans, and the relationship between the two Mausam repositories remain unverified.

The profile updater now neutralizes bare web addresses in imported descriptive text and filters credential or contact-like filenames from generated evidence. A heuristic scan of local profile files found no likely live credentials. The workflows retain one commit-pinned checkout action and job-scoped contents write permissions.

## Phase 10 — Final Testing and Recruiter Review

Thirteen automated tests passed. The added regression covers a future Go repository and Gin framework detection, untrusted repository metadata, evidence filename filtering, and preservation of existing profile sections. Local checks also validated both workflow YAML files, their shell commands, commit paths, schedules, token scopes, and shared concurrency settings. Live hosted workflows and browser rendering remain unverified.

## Phase 11 — Deployment Prepared

DEPLOYMENT.md records the profile-repository check, existing README merge procedure, local and hosted verification, refresh, and recovery steps. The profile is ready for deployment review. Before publication, confirm the remote profile repository and reconcile any existing README. A successful first live refresh, branch-rule check, and GitHub rendering check are still required.

No repositories were created or modified remotely. Nothing was committed or pushed. Deployment awaits explicit approval.

## Phase 11 — Local release, remote deployment blocked

The initial release uses a GitHub noreply address in its commit metadata. The workspace denied GitHub API connections during authentication and destination checks. The configured account label is anushrij16, but authenticated identity and remote repository existence are unverified. Remote creation or merge, push, Actions activation, and both workflow runs remain pending. DEPLOYMENT.md provides the external PowerShell steps and verification commands.
