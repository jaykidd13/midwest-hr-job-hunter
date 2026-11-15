# Expansion Intelligence: Regional Source Research

Research date: 2026-11-15

## Purpose

Build a separate, evidence-backed pipeline for company expansions, new facilities, acquisitions, production changes, and hiring ramps. These are signals for where to research employers, not job postings. The system must not convert projected investment into invented headcount or imply that a project announcement proves an HR vacancy exists.

## Priority source directory

| Priority | Source | Coverage | Why it matters | Official URL |
|---|---|---|---|---|
| 1 | Michigan Business Development Program Projects | Statewide Michigan | Project approvals with company, location, investment, projected jobs, and approval date. The report page states it was updated November 12, 2026. | https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/ |
| 1 | Lansing Economic Area Partnership news | Mid-Michigan | Local business expansion, brownfield redevelopment, workforce and employer growth announcements. | https://www.purelansing.com/stay-connected/news/ |
| 1 | Indiana Economic Development Corporation news | Indiana, including Fort Wayne | State project announcements with investment and expected job creation. | https://iedc.in.gov/events/news |
| 1 | Greater Fort Wayne Inc. news | Fort Wayne and Allen County | Local expansion pipeline, company projects, and workforce initiatives. | https://www.greaterfortwayneinc.com/news/ |
| 1 | City of Fort Wayne economic development news | Fort Wayne | Redevelopment agreements and local project details that may precede or supplement company announcements. | https://www.cityoffortwayne.in.gov/m/newsflash?cat=8 |
| 1 | Ohio Department of Development news | Ohio, including Toledo | State project approvals with new and retained jobs, investment, and payroll. | https://development.ohio.gov/home/news-and-events/all-news |
| 1 | Illinois EDC Business Growth Tracker | Illinois, including Chicagoland | Searchable relocation and expansion tracker with project-level job and capital investment fields. | https://www.illinoisedc.org/relocation-trackers/ |

## Seeded projects in the first release

The application seeds seventeen source-backed project records from official MEDC, Michigan Governor, company, SEC, Indiana, and Ohio sources. Seed data preserves reported qualifiers such as "at least", "up to", and "approximately" rather than displaying every investment as an exact amount. These are project signals, not job listings. Each seeded record includes its source URL and publication or approval date, and the seed operation is idempotent.

- Niowave: Clinton County / Lansing region, at least 73 jobs, more than $85 million in investment. Lifecycle stage: construction, corroborated by Niowave's October 22, 2026 company release, which documents progress at the active construction site and targets operations in 2028. Official careers page: https://niowaveinc.com/careers/
- Prism Controls: Vergennes Township, 28 jobs, $3,824,583 investment.
- Geotab: Madison Heights, at least 26 jobs, approximately $1.8 million investment.
- Taylor Entrance Systems: West Branch, 92 projected jobs, up to $41.94 million investment.
- Cooper Standard: Fairview, 36 projected jobs, up to $2 million investment.
- R.W. LaPine: Kalamazoo, 70 projected jobs, up to $9.5 million investment.
- Shoulder Innovations: Byron Township headquarters relocation, at least 42 new jobs, and at least $4,935,646 in capital investment. Lifecycle stage: construction, supported by the August 6, 2026 SEC lease exhibit stating that the landlord was already building the new 15,200-square-foot facility; its November 5, 2026 Form 10-Q gives an expected substantial-completion window around Q4 2027. Official careers page: https://shoulderinnovations.com/careers/
- Vertical Autonomy: Jackson, 70 projected jobs, up to $27.82 million investment.
- Slate Auto: Troy, 392 projected jobs, up to $10.4 million investment.
- Sweetwater: Fort Wayne, 300 new jobs, $36.7 million distribution-center and campus investment. The City of Fort Wayne source separately identifies 75 temporary construction jobs, which are not included in the 300 new jobs field.
- OPmobility: Rossford, Ohio, 541 full-time-equivalent positions at a new automotive exterior-components manufacturing facility.
- Whirlpool Corporation: Perrysburg, Ohio, 100 full-time-equivalent positions at a new subassembly and plastic injection molding facility.
- Polyethics Industries: Antwerp, Ohio, 250 full-time-equivalent positions at its planned first U.S. manufacturing facility.
- Arc Solutions / Novamatiq: Hicksville, Ohio, 65 full-time-equivalent positions through expansion and operations consolidation.
- Hansae Mobility USA Manufacturing: Chesterfield Township, 102 new jobs, 171 retained jobs, and $93,214,535 in anticipated investment for a 400,000-square-foot manufacturing facility. The performance-based project commitment remains subject to amendment or cancellation. Official careers page: https://recruitingbypaycor.com/career/CareerHome.action?clientId=8a7883c694d8dc7001951acee3b0215e
- Methode Electronics: Southfield headquarters relocation, $3.7 million investment, and 90 additional jobs projected by 2030.
- LG Energy Solution Michigan: Lansing battery plant began production August 18, 2026. The company reported approximately 900 Lansing employees as of August and a target of 1,700 at full-scale production. The 1,700 figure is total facility employment, not incremental new jobs, so the project record does not misstate it as projected new jobs. The official Michigan careers page identifies Lansing as a production and office location.

## Current examples proving source value

These examples were identified during the research pass. They are research candidates, not preloaded project records. Each must be independently checked before entering the project pipeline.

- Michigan MEDC's September 28, 2026 announcement covered Niowave, Prism Controls, and Geotab expansions in Ingham, Kent, and Oakland counties, with at least 127 projected new jobs and more than $90.6 million in investment: https://www.michiganbusiness.org/press-releases/2026/09/business-expansions-in-ingham-kent-oakland-counties/
- Michigan's August 11, 2026 announcement covered Vertical Autonomy, R.W. LaPine, and Shoulder Innovations, with at least 182 projected new jobs and more than $42.2 million in investment: https://www.michiganbusiness.org/press-releases/2026/08/182-new-jobs-three-business-expansions-coming-to-mid-and-west-michigan/
- Indiana's November 5, 2026 monthly update included a Sweetwater distribution-center construction milestone in Fort Wayne and other company growth announcements: https://www.iedc.in.gov/events/news/details/2026/11/05/indiana-is-open-for-business-october%27s-jobs-and-wages-wins
- Fort Wayne's February 2026 redevelopment announcement said Sweetwater's campus expansion would enable 300 new jobs, separately identifying 75 temporary construction jobs: https://www.cityoffortwayne.in.gov/m/newsflash?cat=8
- Ohio's October 26, 2026 Tax Credit Authority update covered 10 projects with 1,359 projected new jobs and more than $2.2 billion in investment: https://development.ohio.gov/home/news-and-events/all-news
- Illinois EDC's tracker says entries meet one or more thresholds: $1 million investment, 20 new jobs, or 20,000 square feet of new space. Its displayed aggregate totals are useful for discovery context, not proof of current openings: https://www.illinoisedc.org/relocation-trackers/

## New Michigan expansion evidence added November 15, 2026

- Hansae Mobility USA Manufacturing: Michigan's September 15 announcement confirms the 400,000-square-foot Chesterfield Township manufacturing facility, $93,214,535 in anticipated capital investment, 102 new jobs, and 171 retained jobs. The investment and hiring commitments are performance-based and may be amended or cancelled. Source: https://www.michiganbusiness.org/press-releases/2026/09/new-jobs-coming-to-chesterfield-township-hansae-mobility/ Official careers page: https://recruitingbypaycor.com/career/CareerHome.action?clientId=8a7883c694d8dc7001951acee3b0215e
- Methode Electronics: Michigan's October 6 announcement confirms the headquarters relocation from Chicago to Southfield, $3.7 million in investment, and 90 additional jobs projected by 2030. Official careers page: https://methode.wd5.myworkdayjobs.com/en-US/methode. The announced starting wage of $29.41 per hour plus benefits describes the new project jobs generally, not any particular HR vacancy. Source: https://www.michiganbusiness.org/press-releases/2026/10/expansion-project-in-oakland-county-creates-90-new-jobs/
- LG Energy Solution Michigan: the company's August 19 newsroom post says production began August 18 at its 226-acre Lansing facility and the plant is expected to employ 1,700 people at full-scale production. A separate company update says the Lansing facility employed about 900 people as of August 2026. Because 1,700 is a total facility headcount target rather than incremental job creation, the project record leaves projected new jobs blank. Official careers page: https://lgenergymi.com/apply-now/ . Production announcement: https://www.lgensol.com/en/company/newsroom-detail?seq=8779
- Niowave stage correction: its October 22, 2026 company release documents progress at the active construction site and gives an operational target of 2028. This moves the existing record from announcement to construction. Source: https://niowaveinc.com/u-s-labor-secretary-highlights-advanced-manufacturing-and-biotech-jobs-during-visit-to-niowave/ . Official careers page: https://niowaveinc.com/careers/
- Shoulder Innovations: MEDC's August 11, 2026 announcement reports at least $4,935,646 in investment and at least 42 new jobs with project-level starting wages of at least $24 per hour plus benefits. The company lists Accounting and Finance, IT, Quality, Supply Chain, and Administrative functions among the project roles. Official careers page: https://shoulderinnovations.com/careers/ . Construction stage is supported by the August 6, 2026 SEC lease exhibit, which says the landlord was already building the new 15,200-square-foot Byron Township facility. Its November 5, 2026 Form 10-Q gives an expected substantial-completion window around Q4 2027. Sources: https://www.michiganbusiness.org/press-releases/2026/08/182-new-jobs-three-business-expansions-coming-to-mid-and-west-michigan/ ; https://ir.shoulderinnovations.com/financial-information/sec-filings/content/0001699350-26-000052/exhibit102-secondamendment.htm ; https://www.sec.gov/Archives/edgar/data/1699350/000169935026000064/si-20260930.htm

## Data collection order

1. MEDC project database and press releases.
2. LEAP news for the Lansing, Jackson, Howell, and nearby markets.
3. Indiana EDC and Greater Fort Wayne Inc. for Fort Wayne and surrounding counties.
4. Ohio Department of Development for Toledo and Northwest Ohio.
5. Illinois EDC tracker for Chicagoland opportunities that may fit the user's rail-access geography.
6. Local planning, zoning, redevelopment, incentive, and permit agendas for earlier-stage signals.
7. Company newsroom and investor relations pages to corroborate project stage, workforce numbers, and timelines.

## Evidence rules

- Prefer the company announcement, state/local government record, or official economic development organization.
- Store the publication date separately from the date the project was entered or checked.
- Record the exact source URL and a concise statement of what it establishes.
- Distinguish projected permanent jobs from temporary construction jobs and retained jobs.
- Distinguish investment amount from workforce size. Never infer headcount from dollars invested.
- Preserve lifecycle stages: announcement, site selection, permitting, construction, equipment installation, initial hiring, ramp-up, steady state, delayed, cancelled, and completed.
- Mark HR staffing potential as a research priority only. It is not a probability estimate.
- Treat third-party reporting as corroboration unless the primary source is unavailable.
- Recheck delayed projects and do not continue ranking cancelled or completed projects as active signals.

## Source scanning and review workflow

The dashboard now supports an on-demand source scan for enabled curated HTTPS sources. The scanner:
- Uses a fixed hostname allowlist derived from the curated source directory.
- Allows only HTTPS redirects that remain on the original source host.
- Applies a 10-second request timeout and a 2 MB response limit.
- Sends a descriptive user agent and conditional request headers when ETag or Last-Modified values are available.
- Records scan time, status, errors, content hashes, and server validators.
- Extracts likely expansion, investment, project, construction, workforce, and hiring text blocks into a candidate review queue.
- Deduplicates repeated candidate signals and reopens a reviewed candidate when its extracted summary materially changes.
- Never creates a job listing or expansion project automatically. A person must inspect the source and decide whether to track it.
- A new candidate can be opened in the project form. The company and project classification remain blank for human confirmation, while the original candidate title, source URL, source type, and extracted summary are carried into the form and preserved as evidence when saved.
- Saving a candidate-backed project marks that candidate reviewed only after the project and evidence records have been written. Invalid, stale, or duplicate submissions do not silently promote the candidate.
- A saved project can be explicitly sent to the regional employer research queue. The handoff creates or updates a company-and-location research record and preserves project stage, projected job estimate, priority score, and the latest source evidence.
- New expansion employers are placed at the top of the research queue so the next small research batch processes them first. Existing employer ATS status, verified feeds, career URLs, and notes are preserved.
- Employer research only discovers career pages and supported ATS boards. A board is promoted into active job scanning only through the existing feed-verification process; expansion estimates are never treated as current vacancies.
- Career-page research rejects non-HTTPS URLs, embedded credentials, nonstandard ports, IP-literal hosts, and localhost-style hosts. ATS identification accepts only supported HTTPS hostnames. During feed verification, the board token in the stored record must match the identifier extracted from the ATS source URL; a successful API response alone does not create a job or prove that an individual vacancy meets the user's compensation criteria. Workday, Paycor, and ADP Workforce Now career boards can be identified as employer research sources, but public-feed adapters are not yet implemented for those platforms. They remain research-only and cannot be promoted into automated scanning.

The scan is user-triggered from the dashboard. It is not a background server scheduler. The separate weekly research automation reports broader regional signals and is not connected to the user's local database.
