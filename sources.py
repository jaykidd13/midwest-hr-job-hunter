"""Curated job discovery sources. Official employer pages take priority."""

SOURCE_CATALOG = [
    ("Pure Michigan Talent Connect", "State job bank", "https://www.mitalent.org/find-a-job", "Government"),
    ("State of Michigan Careers", "Government", "https://www.governmentjobs.com/careers/michigan", "Government"),
    ("USAJOBS", "Federal jobs", "https://www.usajobs.gov/", "Government"),
    ("OhioMeansJobs", "State job bank", "https://ohiomeansjobs.ohio.gov/", "Government"),
    ("Indiana Career Connect", "State job bank", "https://www.indianacareerconnect.com/", "Government"),
    ("IllinoisJobLink", "State job bank", "https://illinoisjoblink.illinois.gov/", "Government"),
    ("Wisconsin Job Center", "State job bank", "https://jobcenterofwisconsin.com/", "Government"),
    ("MinnesotaWorks", "State job bank", "https://www.minnesotaworks.net/", "Government"),
    ("IowaWORKS", "State job bank", "https://www.iowaworks.gov/", "Government"),
    ("Missouri Job Center", "State job bank", "https://jobs.mo.gov/", "Government"),
    ("Michigan State University", "Direct employer", "https://careers.msu.edu/en", "Employer"),
    ("UM Health-Sparrow", "Direct employer", "https://careers.uofmhealthsparrow.org/", "Employer"),
    ("McLaren Health Care", "Direct employer", "https://careers.mclaren.org/", "Employer"),
    ("General Motors", "Direct employer", "https://search-careers.gm.com/en/jobs/", "Employer"),
    ("Consumers Energy", "Direct employer", "https://careers.consumersenergy.com/", "Employer"),
    ("Lansing Community College", "Direct employer", "https://jobs.lcc.edu/en/listing/", "Employer"),
    ("City of Lansing", "Direct employer", "https://www.lansingmi.gov/employment-opportunities", "Employer"),
    ("City of Detroit", "Direct employer", "https://detroitmi.gov/departments/human-resources-department/apply-job", "Employer"),
    ("Pure Lansing Employer Directory", "Regional employer discovery", "https://www.purelansing.com/why-lansing-region/locate-grow/top-employers/", "Research"),
    ("LinkedIn Jobs", "Professional job board", "https://www.linkedin.com/jobs/", "Job board"),
    ("Indeed", "General job board", "https://www.indeed.com/", "Job board"),
    ("ZipRecruiter", "General job board", "https://www.ziprecruiter.com/", "Job board"),
    ("Glassdoor", "Jobs and employer research", "https://www.glassdoor.com/Job/index.htm", "Job board"),
    ("Idealist", "Nonprofit jobs", "https://www.idealist.org/en/jobs", "Specialty board"),
    ("SHRM Career Center", "HR specialty jobs", "https://jobs.shrm.org/", "Specialty board"),
    ("HRCI HR Jobs HQ", "HR specialty jobs", "https://hrjobs.hrci.org/index.cfm", "Specialty board"),
    ("iHireHR", "HR specialty jobs", "https://www.ihirehr.com/search", "Specialty board"),
    ("HR Chief Job Board", "HR jobs directory and community", "https://www.hrchief.com/jobs", "Specialty board"),
    ("CareerOneStop", "U.S. national job discovery", "https://www.careeronestop.org/JobSearch/job-search.aspx", "Government"),
    ("AARP Job Board", "U.S. national job board", "https://www.aarp.org/work/job-search/", "Job board"),
    ("EURES", "European job mobility network", "https://eures.europa.eu/index_en", "International"),
    ("Germany Make it in Germany", "German skilled-worker opportunities", "https://www.make-it-in-germany.com/en/working-in-germany/job-listings", "International"),
    ("UK Find a Job", "United Kingdom job bank", "https://findajob.dwp.gov.uk/", "International"),
    ("Canada Job Bank", "Canadian government job bank", "https://www.jobbank.gc.ca/home", "International"),
    ("Australia Workforce Australia", "Australian job bank", "https://www.workforceaustralia.gov.au/", "International"),
    ("New Zealand Government Jobs", "New Zealand public-sector jobs", "https://jobs.govt.nz/", "International"),
    ("JobsIreland", "Irish job bank", "https://jobsireland.ie/", "International"),
    ("Singapore Careers", "Singapore job discovery", "https://www.mycareersfuture.gov.sg/", "International"),
]

# Craigslist is excluded by default because Michigan Works specifically warns
# job seekers about fraudulent postings there. Other sources are evaluated
# individually rather than blocked just because they are unfamiliar.
BLOCKED_DOMAINS = {"craigslist.org"}

# Additional domains can be placed here as evidence accumulates.

# Search launchpad: prebuilt Google queries for manual job discovery.
# These searches supplement, rather than replace, direct employer portals.
from urllib.parse import quote_plus

ROLE_SEARCH_DEFINITIONS = [
    (
        "Core HR",
        "HR Generalist, Specialist and Manager positions",
        '("HR Generalist" OR "Human Resources Generalist" OR '
        '"HR Specialist" OR "HR Manager")'
    ),
    (
        "HR Business Partners",
        "HRBP, People Partner and strategic HR positions",
        '("HR Business Partner" OR HRBP OR "People Partner" OR '
        '"HR Partner" OR "Human Resources Business Partner")'
    ),
    (
        "Talent Acquisition",
        "Recruiting, sourcing and corporate talent acquisition",
        '("Talent Acquisition" OR Recruiter OR "Corporate Recruiter" OR '
        '"Recruiting Specialist" OR "Talent Acquisition Partner" OR '
        '"Talent Sourcer")'
    ),
    (
        "People Operations and Culture",
        "People Ops, People and Culture, and human capital roles",
        '("People Operations" OR "People Ops" OR "People and Culture" OR '
        '"People & Culture" OR "Human Capital")'
    ),
    (
        "Employee Experience",
        "Employee experience, associate experience and employee success",
        '("Employee Experience" OR "Associate Experience" OR '
        '"People Experience" OR "Employee Success")'
    ),
    (
        "Employee and Labor Relations",
        "Employee relations, investigations and labor relations",
        '("Employee Relations" OR "Labor Relations" OR '
        '"Employee Relations Specialist" OR "Employee Relations Manager")'
    ),
    (
        "HR Operations Leadership",
        "HR operations leadership and people operations management",
        '("HR Operations Manager" OR "HR Operations Lead" OR '
        '"People Operations Manager" OR "HR Services Manager")'
    ),
    (
        "Benefits, Leave and Accommodations",
        "Benefits administration, leave management, FMLA and ADA",
        '("Benefits Specialist" OR "Benefits Administrator" OR '
        '"Leave Administrator" OR "Leave Specialist" OR '
        '"ADA Coordinator" OR "FMLA Administrator")'
    ),
    (
        "Talent Management and Development",
        "Talent management, learning and organizational development",
        '("Talent Management" OR "Talent Development" OR '
        '"Learning and Development" OR "Organizational Development")'
    ),
    (
        "HR-Focused Office Management",
        "Office and administrative management with substantial HR duties",
        '("Office Manager" OR "Administrative Manager" OR '
        '"Business Operations Manager") '
        '(HR OR recruiting OR onboarding OR benefits OR "employee relations")'
    ),
]

ROLE_SEARCHES = []

for label, description, terms in ROLE_SEARCH_DEFINITIONS:
    query = (
        f'{terms} '
        '("Michigan" OR "Chicago" OR "Illinois" OR "Ohio" OR '
        '"Indiana" OR "Wisconsin" OR "Minnesota" OR "remote") '
        '-seasonal -intern -internship'
    )
    ROLE_SEARCHES.append((
        label,
        description,
        query,
        "https://www.google.com/search?q=" + quote_plus(query)
    ))
