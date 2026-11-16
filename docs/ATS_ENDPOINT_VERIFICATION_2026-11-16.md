# ATS Endpoint Verification: DENSO and Detroit Thermal Systems

Verification date: 2026-11-16

## DENSO, Oracle HCM Candidate Experience

Employer portal:
https://hcwt.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs

Official Battle Creek location page:
https://www.denso.com/us-ca/en/careers/locations/battle-creek-thermal/

Findings:
- The public Candidate Experience portal is live and renders job search results, location facets, posting dates, and job categories.
- The portal currently exposes Battle Creek locations and a Human Resources category in indexed search results.
- The portal is an Oracle HCM Candidate Experience deployment.
- Oracle's public REST documentation lists `recruitingCEJobRequisitions` endpoints but explicitly labels the endpoints in that resource category as for Oracle internal use.
- No stable, unauthenticated public JSON/XML feed endpoint was verified for this tenant.
- The public search UI is usable as a source for manual verification, but it is not sufficient evidence to activate an automated API feed.

Official Oracle documentation:
https://docs.oracle.com/en/cloud/saas/human-resources/farws/api-recruiting-ce-job-requisitions.html

Disposition:
- Keep ATS platform as `Oracle HCM`.
- Keep `status: ats_identified`.
- Keep `public_feed_url` blank.
- Do not add DENSO to `job_boards.json` until a supported public endpoint and adapter are verified.

## Detroit Thermal Systems, HiringThing

Public employer portal:
https://detroit-thermal-systems-llc.hiringthing.com/

Official employer careers page:
https://detroitthermalsystems.com/careers/

Findings:
- The public HiringThing page is live and exposes current Romulus vacancies in server-rendered HTML.
- The employer's official careers page identifies Human Resources as a Business Support function.
- HiringThing's product documentation describes an Open API and jobs widget, but the API is an account API and its documentation does not establish an unauthenticated public feed for this employer's tenant.
- No stable, unauthenticated JSON/XML feed endpoint for the Detroit Thermal Systems tenant was verified.
- The public HTML listing page can be manually reviewed. It is not being treated as a supported API feed.

HiringThing documentation:
https://www.hiringthing.com/wp-content/uploads/2022/10/HiringThing-Partner-Playbook.pdf

Disposition:
- Keep ATS platform as `HiringThing`.
- Keep `status: ats_identified`.
- Keep `public_feed_url` blank.
- Do not add Detroit Thermal Systems to `job_boards.json` until a supported public endpoint or documented public widget feed and a tested adapter are available.

## Safety and data-integrity decision

Neither employer has been promoted to `feed_verified`. Neither source has been activated in `job_boards.json`. No job records are generated from search snippets or manually inspected page content. A future adapter must prove stable pagination, requisition identity, location parsing, application URL preservation, and duplicate-safe ingestion before activation.

## Additional regional ATS identification

Verification date: 2026-11-16

The regional employer expansion identified four additional ATS platforms from official employer career portals:

| Employer | Official portal | Identified platform |
|---|---|---|
| Shambaugh & Son | https://careers-emcorgroup.icims.com/jobs/search?hashed=-625856116 | iCIMS |
| Franklin Electric | https://franklin-electric.pinpointhq.com/franklin-electric | Pinpoint |
| Do It Best | https://do-it-best-careers.careerplug.com/jobs | CareerPlug |
| Trelleborg | https://trelleborg-intranet.onecruiter.com/jobs | OneRecruiter |

The detector records the platform and portal URL but deliberately leaves the board token blank. The portal hostname does not provide a verified stable token, and inventing one could create a false feed configuration.

Disposition:
- Mark the ATS platform as identified when the official portal is inspected.
- Keep the public feed URL blank.
- Do not add these employers to `job_boards.json`.
- Do not treat a public HTML job page as an API feed.
- A future adapter must independently verify stable requisition IDs, pagination, locations, application URLs, and duplicate-safe ingestion before activation.
