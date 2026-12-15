"""Qualification and compensation rules for Midwest HR Job Hunter."""

from dataclasses import dataclass, asdict
import re

MIN_SALARY = 70000
MAX_SALARY_START = 140000
HOURLY_FLOOR = MIN_SALARY / 2080


@dataclass
class Evaluation:
    score: int
    decision: str
    salary_status: str
    reasons: list[str]
    missing_or_unclear: list[str]


def _salary_numbers(value):
    if not value:
        return []

    text = str(value).lower().replace(",", "")

    # Remove separately stated bonus, commission and OTE amounts.
    text = re.sub(
        r'\s*(?:\+\s*)?\$?\d+(?:\.\d+)?\s*(?:k|%)?\s*(?:(?:sign[- ]on|annual)\s+)?(?=(?:bonus|commission|ote)\b)',
        '',
        text
    )
    text = re.split(
        r'\b(?:bonus|commission|ote|on[- ]target earnings|incentive pay)\b',
        text,
        maxsplit=1
    )[0]

    pattern = r'(?<![a-z])\$?\s*(\d+(?:\.\d+)?)\s*(k)?'
    matches = list(re.finditer(pattern, text))
    out = [
        float(match.group(1)) * (1000 if match.group(2) else 1)
        for match in matches
    ]

    # In a two-endpoint range, a k suffix on either endpoint
    # also establishes the scale of the other endpoint.
    if len(matches) == 2:
        separator = text[matches[0].end():matches[1].start()]
        is_range = bool(re.fullmatch(r'\s*(?:-|to)\s*', separator))
        first_k = bool(matches[0].group(2))
        second_k = bool(matches[1].group(2))

        if is_range and first_k != second_k:
            if first_k:
                out[1] *= 1000
            else:
                out[0] *= 1000

    return out


def _salary_range_is_reversed(value):
    text = str(value or '').lower().replace(',', '')
    pattern = r'(?<![a-z])\$?\s*(\d+(?:\.\d+)?)\s*(k)?'
    matches = list(re.finditer(pattern, text))

    for index in range(len(matches) - 1):
        separator = text[matches[index].end():matches[index + 1].start()]
        if not re.fullmatch(r'\s*(?:-|to)\s*', separator):
            continue

        endpoints = _salary_numbers(
            matches[index].group(0) + '-' + matches[index + 1].group(0)
        )
        if len(endpoints) == 2 and endpoints[0] > endpoints[1]:
            return True

    return False


def _weekly_hours(text):
    text = str(text or "").lower()

    patterns = [
        r'(\d+(?:\.\d+)?)\s*(?:hours|hrs|hr)\s*(?:per|a|/)\s*week',
        r'(\d+(?:\.\d+)?)\s*(?:hours|hrs|hr)\s*(?:weekly|each week)',
        r'weekly\s*(?:hours|schedule)\s*(?:of|:)?\s*(\d+(?:\.\d+)?)',
        r'part[- ]time.{0,35}?(\d+(?:\.\d+)?)\s*(?:hours|hrs|hr)',
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return float(match.group(1))

    return None



def extract_description_salary(description):
    """Extract explicitly labeled salary and hourly pay figures."""
    text = str(description or '')
    if not text:
        return ''

    amount = r'\$?\s*\d[\d,]*(?:\.\d+)?\s*k?'
    labels = (
        r'base\s+salary|salary\s+range|annual\s+salary|'
        r'base\s+pay|pay\s+range|hourly\s+rate|pay\s+rate|'
        r'starting\s+pay|salary'
    )

    range_pattern = re.compile(
        rf'(?P<label>{labels})'
        rf'(?P<between>[^.!?\n]{{0,100}}?)'
        rf'(?P<low>{amount})\s*(?:-|to|through)\s*(?P<high>{amount})',
        re.I
    )

    for match in range_pattern.finditer(text):
        between = match.group('between')

        if re.search(
            r'\b(?:bonus|commission|ote|equity|incentive)\b',
            between,
            re.I
        ):
            continue

        low_raw = match.group('low').strip()
        high_raw = match.group('high').strip()

        def credible_amount(value):
            value = value.strip().lower()
            return (
                '$' in value
                or ',' in value
                or bool(re.search(r'k\s*$', value))
            )

        # A bare endpoint is acceptable only when the other endpoint
        # establishes the salary scale, as in 70-80k.
        if not (credible_amount(low_raw) or credible_amount(high_raw)):
            continue

        low = low_raw.replace('$', '').strip()
        high = high_raw.replace('$', '').strip()

        context = text[match.start():match.end()+45]
        if re.search(r'\b(?:hourly|per hour|an hour)\b', context, re.I):
            return f'${low}-${high} per hour'

        return f'${low}-${high}'

    single_pattern = re.compile(
        rf'(?P<label>{labels})'
        rf'(?P<between>[^.!?\n]{{0,100}}?)'
        rf'(?P<value>{amount})',
        re.I
    )

    for match in single_pattern.finditer(text):
        between = match.group('between')

        if re.search(
            r'\b(?:bonus|commission|ote|equity|incentive)\b',
            between,
            re.I
        ):
            continue

        raw_value = match.group('value').strip()
        if not (
            '$' in raw_value
            or ',' in raw_value
            or bool(re.search(r'k\s*$', raw_value, re.I))
        ):
            continue

        value = raw_value.replace('$', '').strip()
        context = text[match.start():match.end()+45]

        if re.search(r'\b(?:hourly|per hour|an hour)\b', context, re.I):
            return f'${value} per hour'

        return f'${value}'

    return ''


def salary_check(salary, employment_type='', description=''):
    if not salary or str(salary).strip().lower() in {
        '-', 'not disclosed', 'undisclosed', 'competitive', 'unknown'
    }:
        return 'verify', 'Compensation not disclosed; verify before applying.'

    text = str(salary).lower()
    employment = str(employment_type or '').lower()
    combined = employment + ' ' + str(description or '').lower()

    # A bare 401K token is commonly a retirement benefit, not compensation.
    # Do not interpret it as $401,000 unless the source explicitly labels it
    # as salary/pay or supplies a currency marker.
    if (
        re.search(r'\b401\s*\(?k\)?\b', text)
        and '
        return 'verify', 'Foreign currency detected; convert and verify compensation.'

    nums = _salary_numbers(text)

    if not nums:
        return 'verify', 'Could not reliably interpret compensation; verify before applying.'

    if _salary_range_is_reversed(text):
        return 'verify', 'Salary range endpoints are reversed; verify the compensation figures.'

    low, high = min(nums), max(nums)

    is_hourly = bool(re.search(
        r'/\s*(?:hour|hr)\b|\b(?:hourly|per hour|an hour)\b',
        text
    ))

    is_weekly = bool(re.search(
        r'/\s*week\b|\bper week\b|\bweekly pay\b',
        text
    ))

    is_monthly = bool(re.search(
        r'/\s*month\b|\bper month\b|\bmonthly pay\b',
        text
    ))

    if is_hourly:
        hours = _weekly_hours(combined)

        if hours is None:
            return 'verify', (
                'Hourly pay requires confirmed weekly hours before annualization.'
            )

        if hours <= 0 or hours > 168:
            return 'verify', 'Weekly hours appear invalid; verify the work schedule.'

        low *= hours * 52
        high *= hours * 52
        basis = f'{hours:g} hours per week'

    elif is_weekly:
        low *= 52
        high *= 52
        basis = 'weekly pay annualized'

    elif is_monthly:
        low *= 12
        high *= 12
        basis = 'monthly pay annualized'

    else:
        basis = 'annual compensation'

    if low > MAX_SALARY_START:
        return 'reject', (
            f'Starting {basis} exceeds the $140,000 maximum.'
        )

    if high < MIN_SALARY:
        return 'reject', f'Maximum {basis} is below $70,000.'

    if low < MIN_SALARY:
        return 'overlap', f'{basis.capitalize()} range overlaps $70,000 but starts below it.'

    return 'pass', f'{basis.capitalize()} meets the $70,000 annual earnings threshold.'

def has_any(text, terms):
    return any(term in text for term in terms)


def category_points(text, terms, maximum, label, reasons):
    matches = [term for term in terms if term in text]

    if not matches:
        return 0

    # Reward breadth of relevant evidence without counting every keyword.
    points = min(maximum, round(maximum * (
        0.65 + 0.35 * min(len(matches), 3) / 3
    )))

    reasons.append(f'{label} ({points} points)')
    return points



def is_internship_job(job):
    title = str(job.get('title') or '').lower()
    employment = str(job.get('employment_type') or '').lower()
    desc = str(job.get('description') or '').lower()

    internship_term = r'\b(?:intern|internship|co[\s-]?op)\b'

    return (
        bool(re.search(internship_term, title))
        or bool(re.search(internship_term, employment))
        or bool(re.search(
            r'\b(?:internship|intern)\s+'
            r'(?:position|role|opportunity|program)\b'
            r'|\bposition\s+is\s+(?:an?\s+)?internship\b'
            r'|\b(?:cooperative education|co-op)\s+'
            r'(?:position|role|program)\b',
            desc
        ))
    )


def evaluate_job(job):
    title = str(job.get('title') or '').lower()
    desc = str(job.get('description') or '').lower()
    employment = str(job.get('employment_type') or '').lower()
    text = title + ' ' + desc

    reasons = []
    gaps = []
    score = 0

    salary_value = job.get('salary') or extract_description_salary(
        job.get('description')
    )

    schedule_context = title + ' ' + desc
    structured_hours = job.get('weekly_hours')
    if structured_hours is not None and str(structured_hours).strip():
        structured_hours_text = str(structured_hours).strip()
        if re.fullmatch(r'\d+(?:\.\d+)?', structured_hours_text):
            structured_hours_text += ' hours per week'
        schedule_context += ' ' + structured_hours_text

    salary_status, salary_reason = salary_check(
        salary_value,
        employment,
        schedule_context
    )
    reasons.append(salary_reason)


    # Exclude physician/provider contracting and payment administration.
    provider_admin_terms = (
        'physician/provider compensation arrangements',
        'physician compensation arrangements',
        'provider compensation arrangements',
        'physician network administration',
        'physician contracting process',
        'provider contracting',
        'payments to physicians',
        'physician payment controls',
    )
    provider_admin_title = (
        any(term in title for term in ('physician', 'provider', 'medical staff'))
        and any(term in title for term in (
            'compensation', 'contract', 'contracting', 'payment'
        ))
    )
    provider_admin_description = (
        any(term in desc for term in provider_admin_terms)
        and any(term in title for term in (
            'compensation', 'contract', 'contracting', 'payment'
        ))
    )
    if provider_admin_title or provider_admin_description:
        return Evaluation(
            0, 'reject', salary_status,
            reasons + [
                'Physician/provider contracting or payment administration is outside HR compensation.'
            ],
            gaps
        )

    # Exclude positions explicitly identified as seasonal.
    # Do not reject permanent roles merely because their description
    # mentions seasonal products, demand, staffing or business activity.
    seasonal_position = (
        'seasonal' in (employment + ' ' + title)
        or bool(re.search(
            r'\b(?:seasonal|season)\s+(?:position|role|employment|job)\b'
            r'|\b(?:position|role|employment|job)\s+is\s+seasonal\b'
            r'|\btemporary\s+seasonal\b',
            title + ' ' + desc
        ))
    )

    if seasonal_position:
        return Evaluation(
            0, 'reject', salary_status,
            reasons + ['Seasonal employment is outside the target.'],
            gaps
        )

    # Exclude internships and cooperative student placements.
    # Use employment type and title tokens, plus explicit descriptions
    # identifying the position itself as an internship.
    if is_internship_job(job):
        return Evaluation(
            0, 'reject', salary_status,
            reasons + ['Internship employment is outside the target.'],
            gaps
        )

    # Exclude clearly standalone non-HR job families before keyword scoring.
    # Keep ambiguous HR specialties (for example, Benefits Specialist) eligible
    # for evidence-based review; only narrowly named admin/finance/warehouse
    # titles are hard exclusions.
    standalone_non_hr_titles = (
        (r'\bbenefits? administrator\b',
         'Standalone benefits administration is outside the target HR role mix.'),
        (r'\bretirement (?:plan )?(?:administrator|analyst|coordinator)\b',
         'Standalone retirement-plan administration is outside the target.'),
        (r'\bpension (?:administrator|analyst|coordinator)\b',
         'Standalone pension administration is outside the target.'),
        (r'\b(?:financial|finance) analyst\b',
         'Finance analysis is outside the target HR job families.'),
        (r'\b(?:staff|senior )?accountant\b',
         'Accounting is outside the target HR job families.'),
        (r'\bwarehouse (?:manager|supervisor|coordinator|lead)\b',
         'Warehouse operations is outside the target HR job families.'),
    )
    for pattern, exclusion_reason in standalone_non_hr_titles:
        if re.search(pattern, title, re.I):
            return Evaluation(
                0, 'reject', salary_status,
                reasons + [exclusion_reason],
                gaps
            )

    if salary_status == 'reject':
        return Evaluation(0, 'reject', salary_status, reasons, gaps)

    # Identify the job family from its title.
    title_groups = [
        (
            ('talent acquisition', 'recruiter', 'recruiting',
             'recruitment', 'talent partner', 'sourcing specialist'),
            25, 'Talent acquisition role'
        ),
        (
            ('hr business partner', 'human resources business partner',
             'hrbp', 'people business partner', 'people partner',
             'hr partner'),
            20, 'HR business partner role'
        ),
        (
            ('hr generalist', 'human resources generalist'),
            20, 'HR generalist role'
        ),
        (
            ('employee relations', 'labor relations'),
            20, 'Employee relations role'
        ),
        (
            ('hr operations', 'human resources operations',
             'people operations'),
            17, 'HR operations role'
        ),
        (
            ('people & culture', 'people and culture',
             'human capital'),
            22, 'People and Culture role'
        ),
        (
            ('talent management', 'talent development'),
            17, 'Talent management role'
        ),
        (
            ('hr coordinator', 'human resources coordinator',
             'people coordinator', 'personnel coordinator'),
            15, 'HR coordination role'
        ),
        (
            ('hr specialist', 'human resources specialist'),
            15, 'HR specialist role'
        ),
        (
            ('benefits specialist',),
            15, 'Employee benefits specialist role'
        ),
        (
            ('chief human resources officer', 'chief people officer',
             'vice president of human resources', 'vp of human resources',
             'vice president of hr', 'vp of hr',
             'director of human resources', 'director of hr',
             'human resources director', 'hr director',
             'director, human resources', 'director, hr',
             'people director'),
            23, 'HR director or executive leadership role'
        ),
        (
            ('hr service delivery partner',
             'human resources service delivery partner',
             'hr service delivery', 'human resources service delivery',
             'hr shared services'),
            40, 'HR service delivery and shared services role'
        ),
        (
            ('retirement plans', 'retirement plan manager',
             'retirement benefits manager'),
            18, 'Retirement plan and employee benefits management role'
        ),
        (
            ('human resources manager', 'hr manager',
             'people manager'),
            16, 'HR management role'
        ),
    ]

    title_matched = False

    for terms, points, label in title_groups:
        if has_any(title, terms):
            score += points
            reasons.append(f'{label} ({points} points)')
            title_matched = True
            break

    compensation_hr_signals = (
        'employee compensation', 'employee pay',
        'salary structure', 'salary structures',
        'pay equity', 'merit increases',
        'merit review', 'total rewards',
        'hr compensation', 'human resources compensation',
        'compensation program', 'compensation programs',
        'job evaluation', 'job leveling',
        'incentive compensation for employees'
    )

    if (
        not title_matched
        and has_any(title, ('compensation analyst', 'compensation specialist'))
        and has_any(text, compensation_hr_signals)
    ):
        score += 8
        reasons.append('HR compensation analysis role (8 points)')
        title_matched = True

    # Employee Experience and Workplace Experience titles can describe
    # either HR work or customer/facilities work. Require HR evidence.
    hr_duty_signals = (
        'recruiting', 'recruitment', 'talent acquisition',
        'interviewing', 'candidate sourcing',
        'onboarding', 'offboarding',
        'benefits administration', 'benefit administration',
        'employee relations', 'personnel records',
        'employee records', 'hr compliance',
        'employment compliance', 'employee handbook',
        'leave administration', 'leave management',
        'performance management', 'corrective action',
        'employee training', 'training and development',
        'workforce development', 'workers compensation',
        'fmla', 'ada accommodation', 'hris',
        'human resources information system',
        'labor relations', 'employee engagement',
        'workforce administration', 'payroll administration',
        'employment law', 'employee lifecycle'
    )

    hr_duty_count = len({
        term for term in hr_duty_signals if term in text
    })

    if not title_matched and has_any(title, (
        'employee experience', 'associate experience',
        'people experience', 'employee success'
    )) and hr_duty_count >= 2:
        score += 16
        reasons.append(
            'Employee Experience role with identifiable HR responsibilities (16 points)'
        )
        title_matched = True

    if not title_matched and 'workplace experience' in title and hr_duty_count >= 3:
        score += 15
        reasons.append(
            'Workplace Experience role with substantial HR responsibilities (15 points)'
        )
        title_matched = True

    # Office and administrative management roles count only when the
    # description demonstrates a meaningful HR component.
    office_management_titles = (
        'office manager', 'administrative manager',
        'admin manager', 'office administrator'
    )

    if not title_matched and has_any(title, office_management_titles):
        if hr_duty_count >= 3:
            score += 16
            reasons.append(
                f'HR-focused office or administrative management role '
                f'({hr_duty_count} distinct HR duty signals, 16 points)'
            )
            title_matched = True
        elif hr_duty_count >= 1:
            score += 5
            reasons.append(
                'Office management role with limited HR responsibilities (5 points)'
            )

    if not title_matched and has_any(title, (
        'human resources', 'hr ', 'people ',
        'talent', 'recruit'
    )):
        score += 12
        reasons.append('Related HR or people role (12 points)')

    # Core HR operations and administration.
    score += category_points(
        text,
        (
            'hr operations', 'human resources operations',
            'employee lifecycle', 'onboarding', 'offboarding',
            'personnel records', 'employee records',
            'policy administration', 'hr administration',
            'human resources administration',
            'employment changes', 'compliance',
            'employee support', 'workforce administration',
            'benefits administration', 'benefit administration',
            'employee experience', 'people experience',
            'people and culture', 'people & culture',
            'employee lifecycle management'
        ),
        15, 'HR operations and administration', reasons
    )

    # Employee relations and manager support.
    score += category_points(
        text,
        (
            'employee relations', 'workplace investigation',
            'investigations', 'corrective action',
            'progressive discipline', 'manager coaching',
            'conflict resolution', 'performance management',
            'employee complaints', 'workplace concerns',
            'employee engagement', 'management consultation',
            'workplace culture', 'employee experience',
            'employee development', 'training and development'
        ),
        16, 'Employee relations', reasons
    )

    score += category_points(
        text,
        (
            'manager support', 'advise managers',
            'coach managers', 'business partnership',
            'strategic partner', 'organizational effectiveness',
            'leadership consultation', 'workforce strategy'
        ),
        8, 'Manager and leadership support', reasons
    )

    # Talent acquisition is a complete job family, not a minor bonus.
    score += category_points(
        text,
        (
            'talent acquisition', 'full-cycle recruiting',
            'full cycle recruiting', 'full-cycle recruitment',
            'full cycle recruitment', 'corporate recruiter',
            'recruiter', 'recruiting', 'recruitment',
            'candidate sourcing', 'talent sourcing',
            'candidate pipeline', 'staffing agency',
            'requisition management', 'job requisitions',
            'candidate experience', 'talent pipeline'
        ),
        30, 'Talent acquisition and recruiting', reasons
    )

    score += category_points(
        text,
        (
            'time-to-hire', 'time to hire',
            'time-to-fill', 'time to fill',
            'recruiting metrics', 'recruitment metrics',
            'interview coordination', 'offer management',
            'applicant tracking', 'sourcing strategy',
            'recruiting strategy', 'hiring strategy',
            'workforce planning',
            'recruitment process', 'recruitment planning',
            'candidate screening', 'screening candidates',
            'hiring managers', 'outbound sourcing',
            'talent market insights', 'candidate engagement',
            'technical recruiting', 'talent attraction',
            'candidate pipeline development'
        ),
        15, 'Recruiting operations and hiring metrics', reasons
    )

    # Leave, accommodations and compliance.
    score += category_points(
        text,
        (
            'fmla', 'ada', 'leave administration',
            'leave management', 'accommodation',
            'interactive process', 'disability accommodation',
            'medical leave', 'protected leave'
        ),
        8, 'Leave and accommodation administration', reasons
    )

    # Benefits, learning and employee development.
    score += category_points(
        text,
        (
            'benefits administration', 'benefit administration',
            'benefits enrollment', 'open enrollment',
            'learning and development', 'employee training',
            'training programs', 'leadership development',
            'career development', 'workforce development'
        ),
        8, 'Benefits and employee development', reasons
    )

    # Employer-sponsored retirement plans are an employee benefits
    # specialty, including fiduciary and regulatory administration.
    score += category_points(
        text,
        (
            'retirement plan administration',
            'retirement plans', 'retirement plan',
            'employer-sponsored retirement',
            'defined benefit', 'defined contribution',
            '401(k)', '403(b)', 'pension administration',
            'fiduciary oversight', 'employee benefit laws',
            'erisa compliance'
        ),
        12, 'Retirement plans and benefits administration', reasons
    )

    # HRIS and recruiting technology.
    score += category_points(
        text,
        (
            'hris', 'adp', 'paycor', 'workday',
            'applicant tracking system', 'ats',
            'greenhouse', 'lever', 'applicantpro',
            'human resources information system',
            'hr technology', 'system implementation',
            'data integrity', 'hr reporting'
        ),
        7, 'HRIS and recruiting systems', reasons
    )

    # Compensation, reporting and workforce analysis.
    score += category_points(
        text,
        (
            'compensation', 'merit', 'wage analysis',
            'salary analysis', 'pay equity',
            'turnover', 'headcount', 'retention analysis',
            'workforce analytics', 'labor cost',
            'compensation analysis'
        ),
        6, 'Compensation and workforce analytics', reasons
    )

    # Operational and manufacturing experience.
    score += category_points(
        text,
        (
            'manufacturing', 'automotive', 'production',
            'hourly workforce', 'multi-site',
            'industrial', 'distribution center',
            'plant operations', 'blue collar workforce'
        ),
        4, 'Operational workforce experience', reasons
    )

    # Relevant professional credentials.
    if has_any(text, ('shrm-cp', 'shrm-scp', 'phr', 'sphr')):
        score += 3
        reasons.append('HR professional certification (3 points)')

    # Deprioritize only roles requiring extensive dedicated payroll processing.
    # General HR, payroll, and benefits experience is not treated as
    # dedicated payroll specialization.
    payroll_patterns = [
        r"(\d+)\+?\s+years?\s+(?:of\s+)?dedicated\s+payroll\s+processing",
        r"dedicated\s+payroll\s+processing.{0,35}?(\d+)\+?\s+years?"
    ]

    payroll_years = []
    for pattern in payroll_patterns:
        payroll_years.extend(
            int(value) for value in re.findall(pattern, text)
        )

    if payroll_years and max(payroll_years) >= 5:
        required_payroll_years = max(payroll_years)
        score -= 12
        gaps.append(
            f"Requires {required_payroll_years}+ years of dedicated payroll "
            "processing experience. Deprioritized because payroll is not a primary target."
        )
        reasons.append("Dedicated payroll specialization penalty (-12 points)")

    # HR experience requirements:
    # Use the lower endpoint of a stated range.
    # Under 6 years is eligible, exactly 6 is review, and 7+ is rejected.
    # Preferred experience alone does not trigger the rule.

    experience_text = text
    number_words = {
        "one": "1", "two": "2", "three": "3", "four": "4",
        "five": "5", "six": "6", "seven": "7", "eight": "8",
        "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
        "thirteen": "13", "fourteen": "14", "fifteen": "15",
        "sixteen": "16", "seventeen": "17", "eighteen": "18",
        "nineteen": "19", "twenty": "20"
    }
    for word, digit in number_words.items():
        experience_text = re.sub(
            rf"\b{word}\b", digit, experience_text, flags=re.I
        )

    experience_text = re.sub(
        r"\b(\d+)\s+or\s+more\s+years?\b",
        r"\1+ years", experience_text, flags=re.I
    )

    hr_experience_range_patterns = [
        r"(?<!\d)(\d+)\s*(?:-|–|to)\s*(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+)?(?:human resources|hr)\b",
        r"(?<!\d)(\d+)\s*(?:-|–|to)\s*(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+)?(?:experience|background)\s+(?:in|within)\s+(?:an?\s+)?(?:human resources|hr)\b",
        r"(?:human resources|hr)\s+(?:experience|background)\s+(?:of\s+)?(\d+)\s*(?:-|–|to)\s*(\d+)\s+years?['’]?",
        r"(?:human resources|hr)\s+(?:experience|background)\s*(?:[:\-]\s*)?(?:(?:required|is|minimum|at\s+least)\s*:?\s*)?\(?\s*(\d+)\s*(?:-|–|to)\s*(\d+)\s+years?['’]?(?=\s|[.,;:!?)]|$)",
    ]

    hr_experience_patterns = [
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+|related\s+)?(?:human resources|hr)\b",
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+|related\s+)?(?:experience|background)\s+(?:in|within|as)\s+(?:an?\s+)?(?:human resources|hr)\b",
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:experience|background)\s+(?:leading|managing|overseeing|directing)\s+(?:hr|human resources)\b",
        r"(?:human resources|hr)\s+(?:experience|background)\s+(?:of\s+)?(?:at\s+least\s+|a\s+minimum\s+of\s+)?(\d+)\+?\s+years?['’]?",
    ]

    preferred_experience_terms = (
        "preferred", "preferably", "desired", "ideally",
        "a plus", "nice to have"
    )

    def experience_context(start, end):
        left = max(
            experience_text.rfind(mark, 0, start)
            for mark in (".", "!", "?", ";", ",", "\n")
        ) + 1
        right_candidates = [
            position for position in (
                experience_text.find(mark, end)
                for mark in (".", "!", "?", ";", ",", "\n")
            ) if position != -1
        ]
        right = min(right_candidates) if right_candidates else len(experience_text)
        clause = experience_text[left:right]
        clause = re.sub(r"\([^)]*\)", " ", clause)
        return clause.lower()

    required_hr_years = []
    experience_ranges = []

    for pattern in hr_experience_range_patterns:
        for match in re.finditer(pattern, experience_text, re.I):
            match_start, match_end = match.span()
            if any(match_start < old_end and match_end > old_start
                   for old_start, old_end in experience_ranges):
                continue
            if has_any(
                experience_context(match_start, match_end),
                preferred_experience_terms
            ):
                continue
            experience_ranges.append((match_start, match_end))
            required_hr_years.append(int(match.group(1)))

    for pattern in hr_experience_patterns:
        for match in re.finditer(pattern, experience_text, re.I):
            match_start, match_end = match.span()
            if any(match_start < range_end and match_end > range_start
                   for range_start, range_end in experience_ranges):
                continue
            if has_any(
                experience_context(match_start, match_end),
                preferred_experience_terms
            ):
                continue
            required_hr_years.append(int(match.group(1)))

    hard_hr_experience_reject = False

    if required_hr_years:
        required = max(required_hr_years)

        if required >= 7:
            hard_hr_experience_reject = True
            gaps.append(
                f'Posting requires {required}+ years of HR experience. '
                'This exceeds the current 6-year review ceiling.'
            )
            reasons.append('HR experience requirement exceeds the 6-year limit.')
        elif required == 6:
            gaps.append(
                'Posting requires 6 years of HR experience. '
                'Flagged for individual review.'
            )

    # Distinguish employer-side bargaining requirements from general
    # labor relations or experience working in a union environment.
    bargaining_terms = (
        'lead collective bargaining negotiations',
        'lead labor negotiations',
        'negotiate collective bargaining agreements',
        'negotiate labor agreements',
        'serve as chief negotiator',
        'chief labor negotiator'
    )

    if has_any(text, bargaining_terms):
        gaps.append(
            'Posting specifically requires leading or negotiating labor agreements. '
            'Employer-side bargaining experience is not established.'
        )

    degree_context = ' '.join(
        re.findall(r'[^.!?]*(?:degree|bachelor|master)[^.!?]*', text)
    )

    hr_degree_required = (
        'degree in human resources' in degree_context
        or 'degree in human resource management' in degree_context
        or 'hr degree required' in degree_context
    )

    accepted_alternative_fields = (
        'communications', 'psychology', 'business administration',
        'engineering', 'social science', 'or similar',
        'related field', 'equivalent experience'
    )

    if (
        hr_degree_required
        and not has_any(degree_context, accepted_alternative_fields)
    ):
        gaps.append(
            'Posting specifies an HR-related degree without clearly stating '
            'whether equivalent education or another field is accepted.'
        )

    if not title_matched and not has_any(title, (
        'human resources', 'hr ', 'people ',
        'talent', 'recruit'
    )):
        score = min(score, 45)
        gaps.append(
            'Job title does not clearly identify an HR, recruiting, '
            'employee relations or people role.'
        )

    score = max(0, min(100, score))

    # Standalone payroll processing roles are outside the user's target.
    # Payroll duties inside broader HR roles remain eligible.
    standalone_payroll_reject = (
        has_any(title, (
            'payroll specialist', 'payroll administrator',
            'payroll coordinator', 'payroll clerk',
            'payroll manager', 'payroll analyst'
        ))
        and not has_any(title, (
            'human resources', ' hr ', 'people',
            'talent', 'employee relations'
        ))
    )

    # A 7+ year required HR experience threshold is a hard rejection.
    if hard_hr_experience_reject or standalone_payroll_reject:
        decision = 'reject'
    elif gaps:
        decision = 'review'
    elif salary_status == 'overlap':
        decision = 'review'
    elif score >= 80:
        decision = 'strong_match'
    elif score >= 70:
        decision = 'qualified'
    elif score >= 58:
        decision = 'review'
    else:
        decision = 'reject'

    # Office and workplace experience titles without enough HR evidence
    # should not remain in the review queue as apparent HR opportunities.
    non_hr_adjacent_titles = (
        'office manager', 'administrative manager',
        'admin manager', 'office administrator',
        'workplace experience'
    )
    if (
        not title_matched
        and score < 58
        and has_any(title, non_hr_adjacent_titles)
    ):
        decision = 'reject'

    # Salary verification remains independent of qualification.
    if (
        not hard_hr_experience_reject
        and not standalone_payroll_reject
        and salary_status == 'verify'
        and (
            decision != 'reject'
            or (title_matched and score >= 40)
        )
    ):
        decision = 'salary_verification'

    return Evaluation(
        score, decision, salary_status, reasons, gaps
    )


def evaluation_dict(job):
    return asdict(evaluate_job(job))
 not in text
        and not re.search(r'\b(?:salary|base pay|base salary|compensation)\b', text)
    ):
        return 'verify', '401(k) reference is ambiguous and cannot be treated as salary.'

    if re.search(r'\b(?:eur|gbp|cad|aud|nzd|sgd)\b|[€£]', text):
        return 'verify', 'Foreign currency detected; convert and verify compensation.'

    nums = _salary_numbers(text)

    if not nums:
        return 'verify', 'Could not reliably interpret compensation; verify before applying.'

    if _salary_range_is_reversed(text):
        return 'verify', 'Salary range endpoints are reversed; verify the compensation figures.'

    low, high = min(nums), max(nums)

    is_hourly = bool(re.search(
        r'/\s*(?:hour|hr)\b|\b(?:hourly|per hour|an hour)\b',
        text
    ))

    is_weekly = bool(re.search(
        r'/\s*week\b|\bper week\b|\bweekly pay\b',
        text
    ))

    is_monthly = bool(re.search(
        r'/\s*month\b|\bper month\b|\bmonthly pay\b',
        text
    ))

    if is_hourly:
        hours = _weekly_hours(combined)

        if hours is None:
            return 'verify', (
                'Hourly pay requires confirmed weekly hours before annualization.'
            )

        if hours <= 0 or hours > 168:
            return 'verify', 'Weekly hours appear invalid; verify the work schedule.'

        low *= hours * 52
        high *= hours * 52
        basis = f'{hours:g} hours per week'

    elif is_weekly:
        low *= 52
        high *= 52
        basis = 'weekly pay annualized'

    elif is_monthly:
        low *= 12
        high *= 12
        basis = 'monthly pay annualized'

    else:
        basis = 'annual compensation'

    if low > MAX_SALARY_START:
        return 'reject', (
            f'Starting {basis} exceeds the $140,000 maximum.'
        )

    if high < MIN_SALARY:
        return 'reject', f'Maximum {basis} is below $70,000.'

    if low < MIN_SALARY:
        return 'overlap', f'{basis.capitalize()} range overlaps $70,000 but starts below it.'

    return 'pass', f'{basis.capitalize()} meets the $70,000 annual earnings threshold.'

def has_any(text, terms):
    return any(term in text for term in terms)


def category_points(text, terms, maximum, label, reasons):
    matches = [term for term in terms if term in text]

    if not matches:
        return 0

    # Reward breadth of relevant evidence without counting every keyword.
    points = min(maximum, round(maximum * (
        0.65 + 0.35 * min(len(matches), 3) / 3
    )))

    reasons.append(f'{label} ({points} points)')
    return points



def is_internship_job(job):
    title = str(job.get('title') or '').lower()
    employment = str(job.get('employment_type') or '').lower()
    desc = str(job.get('description') or '').lower()

    internship_term = r'\b(?:intern|internship|co[\s-]?op)\b'

    return (
        bool(re.search(internship_term, title))
        or bool(re.search(internship_term, employment))
        or bool(re.search(
            r'\b(?:internship|intern)\s+'
            r'(?:position|role|opportunity|program)\b'
            r'|\bposition\s+is\s+(?:an?\s+)?internship\b'
            r'|\b(?:cooperative education|co-op)\s+'
            r'(?:position|role|program)\b',
            desc
        ))
    )


def evaluate_job(job):
    title = str(job.get('title') or '').lower()
    desc = str(job.get('description') or '').lower()
    employment = str(job.get('employment_type') or '').lower()
    text = title + ' ' + desc

    reasons = []
    gaps = []
    score = 0

    salary_value = job.get('salary') or extract_description_salary(
        job.get('description')
    )

    schedule_context = title + ' ' + desc
    structured_hours = job.get('weekly_hours')
    if structured_hours is not None and str(structured_hours).strip():
        structured_hours_text = str(structured_hours).strip()
        if re.fullmatch(r'\d+(?:\.\d+)?', structured_hours_text):
            structured_hours_text += ' hours per week'
        schedule_context += ' ' + structured_hours_text

    salary_status, salary_reason = salary_check(
        salary_value,
        employment,
        schedule_context
    )
    reasons.append(salary_reason)


    # Exclude physician/provider contracting and payment administration.
    provider_admin_terms = (
        'physician/provider compensation arrangements',
        'physician compensation arrangements',
        'provider compensation arrangements',
        'physician network administration',
        'physician contracting process',
        'provider contracting',
        'payments to physicians',
        'physician payment controls',
    )
    provider_admin_title = (
        any(term in title for term in ('physician', 'provider', 'medical staff'))
        and any(term in title for term in (
            'compensation', 'contract', 'contracting', 'payment'
        ))
    )
    provider_admin_description = (
        any(term in desc for term in provider_admin_terms)
        and any(term in title for term in (
            'compensation', 'contract', 'contracting', 'payment'
        ))
    )
    if provider_admin_title or provider_admin_description:
        return Evaluation(
            0, 'reject', salary_status,
            reasons + [
                'Physician/provider contracting or payment administration is outside HR compensation.'
            ],
            gaps
        )

    # Exclude positions explicitly identified as seasonal.
    # Do not reject permanent roles merely because their description
    # mentions seasonal products, demand, staffing or business activity.
    seasonal_position = (
        'seasonal' in (employment + ' ' + title)
        or bool(re.search(
            r'\b(?:seasonal|season)\s+(?:position|role|employment|job)\b'
            r'|\b(?:position|role|employment|job)\s+is\s+seasonal\b'
            r'|\btemporary\s+seasonal\b',
            title + ' ' + desc
        ))
    )

    if seasonal_position:
        return Evaluation(
            0, 'reject', salary_status,
            reasons + ['Seasonal employment is outside the target.'],
            gaps
        )

    # Exclude internships and cooperative student placements.
    # Use employment type and title tokens, plus explicit descriptions
    # identifying the position itself as an internship.
    if is_internship_job(job):
        return Evaluation(
            0, 'reject', salary_status,
            reasons + ['Internship employment is outside the target.'],
            gaps
        )

    # Exclude clearly standalone non-HR job families before keyword scoring.
    # Keep ambiguous HR specialties (for example, Benefits Specialist) eligible
    # for evidence-based review; only narrowly named admin/finance/warehouse
    # titles are hard exclusions.
    standalone_non_hr_titles = (
        (r'\bbenefits? administrator\b',
         'Standalone benefits administration is outside the target HR role mix.'),
        (r'\bretirement (?:plan )?(?:administrator|analyst|coordinator)\b',
         'Standalone retirement-plan administration is outside the target.'),
        (r'\bpension (?:administrator|analyst|coordinator)\b',
         'Standalone pension administration is outside the target.'),
        (r'\b(?:financial|finance) analyst\b',
         'Finance analysis is outside the target HR job families.'),
        (r'\b(?:staff|senior )?accountant\b',
         'Accounting is outside the target HR job families.'),
        (r'\bwarehouse (?:manager|supervisor|coordinator|lead)\b',
         'Warehouse operations is outside the target HR job families.'),
    )
    for pattern, exclusion_reason in standalone_non_hr_titles:
        if re.search(pattern, title, re.I):
            return Evaluation(
                0, 'reject', salary_status,
                reasons + [exclusion_reason],
                gaps
            )

    if salary_status == 'reject':
        return Evaluation(0, 'reject', salary_status, reasons, gaps)

    # Identify the job family from its title.
    title_groups = [
        (
            ('talent acquisition', 'recruiter', 'recruiting',
             'recruitment', 'talent partner', 'sourcing specialist'),
            25, 'Talent acquisition role'
        ),
        (
            ('hr business partner', 'human resources business partner',
             'hrbp', 'people business partner', 'people partner',
             'hr partner'),
            20, 'HR business partner role'
        ),
        (
            ('hr generalist', 'human resources generalist'),
            20, 'HR generalist role'
        ),
        (
            ('employee relations', 'labor relations'),
            20, 'Employee relations role'
        ),
        (
            ('hr operations', 'human resources operations',
             'people operations'),
            17, 'HR operations role'
        ),
        (
            ('people & culture', 'people and culture',
             'human capital'),
            22, 'People and Culture role'
        ),
        (
            ('talent management', 'talent development'),
            17, 'Talent management role'
        ),
        (
            ('hr coordinator', 'human resources coordinator',
             'people coordinator', 'personnel coordinator'),
            15, 'HR coordination role'
        ),
        (
            ('hr specialist', 'human resources specialist'),
            15, 'HR specialist role'
        ),
        (
            ('benefits specialist',),
            15, 'Employee benefits specialist role'
        ),
        (
            ('chief human resources officer', 'chief people officer',
             'vice president of human resources', 'vp of human resources',
             'vice president of hr', 'vp of hr',
             'director of human resources', 'director of hr',
             'human resources director', 'hr director',
             'director, human resources', 'director, hr',
             'people director'),
            23, 'HR director or executive leadership role'
        ),
        (
            ('hr service delivery partner',
             'human resources service delivery partner',
             'hr service delivery', 'human resources service delivery',
             'hr shared services'),
            40, 'HR service delivery and shared services role'
        ),
        (
            ('retirement plans', 'retirement plan manager',
             'retirement benefits manager'),
            18, 'Retirement plan and employee benefits management role'
        ),
        (
            ('human resources manager', 'hr manager',
             'people manager'),
            16, 'HR management role'
        ),
    ]

    title_matched = False

    for terms, points, label in title_groups:
        if has_any(title, terms):
            score += points
            reasons.append(f'{label} ({points} points)')
            title_matched = True
            break

    compensation_hr_signals = (
        'employee compensation', 'employee pay',
        'salary structure', 'salary structures',
        'pay equity', 'merit increases',
        'merit review', 'total rewards',
        'hr compensation', 'human resources compensation',
        'compensation program', 'compensation programs',
        'job evaluation', 'job leveling',
        'incentive compensation for employees'
    )

    if (
        not title_matched
        and has_any(title, ('compensation analyst', 'compensation specialist'))
        and has_any(text, compensation_hr_signals)
    ):
        score += 8
        reasons.append('HR compensation analysis role (8 points)')
        title_matched = True

    # Employee Experience and Workplace Experience titles can describe
    # either HR work or customer/facilities work. Require HR evidence.
    hr_duty_signals = (
        'recruiting', 'recruitment', 'talent acquisition',
        'interviewing', 'candidate sourcing',
        'onboarding', 'offboarding',
        'benefits administration', 'benefit administration',
        'employee relations', 'personnel records',
        'employee records', 'hr compliance',
        'employment compliance', 'employee handbook',
        'leave administration', 'leave management',
        'performance management', 'corrective action',
        'employee training', 'training and development',
        'workforce development', 'workers compensation',
        'fmla', 'ada accommodation', 'hris',
        'human resources information system',
        'labor relations', 'employee engagement',
        'workforce administration', 'payroll administration',
        'employment law', 'employee lifecycle'
    )

    hr_duty_count = len({
        term for term in hr_duty_signals if term in text
    })

    if not title_matched and has_any(title, (
        'employee experience', 'associate experience',
        'people experience', 'employee success'
    )) and hr_duty_count >= 2:
        score += 16
        reasons.append(
            'Employee Experience role with identifiable HR responsibilities (16 points)'
        )
        title_matched = True

    if not title_matched and 'workplace experience' in title and hr_duty_count >= 3:
        score += 15
        reasons.append(
            'Workplace Experience role with substantial HR responsibilities (15 points)'
        )
        title_matched = True

    # Office and administrative management roles count only when the
    # description demonstrates a meaningful HR component.
    office_management_titles = (
        'office manager', 'administrative manager',
        'admin manager', 'office administrator'
    )

    if not title_matched and has_any(title, office_management_titles):
        if hr_duty_count >= 3:
            score += 16
            reasons.append(
                f'HR-focused office or administrative management role '
                f'({hr_duty_count} distinct HR duty signals, 16 points)'
            )
            title_matched = True
        elif hr_duty_count >= 1:
            score += 5
            reasons.append(
                'Office management role with limited HR responsibilities (5 points)'
            )

    if not title_matched and has_any(title, (
        'human resources', 'hr ', 'people ',
        'talent', 'recruit'
    )):
        score += 12
        reasons.append('Related HR or people role (12 points)')

    # Core HR operations and administration.
    score += category_points(
        text,
        (
            'hr operations', 'human resources operations',
            'employee lifecycle', 'onboarding', 'offboarding',
            'personnel records', 'employee records',
            'policy administration', 'hr administration',
            'human resources administration',
            'employment changes', 'compliance',
            'employee support', 'workforce administration',
            'benefits administration', 'benefit administration',
            'employee experience', 'people experience',
            'people and culture', 'people & culture',
            'employee lifecycle management'
        ),
        15, 'HR operations and administration', reasons
    )

    # Employee relations and manager support.
    score += category_points(
        text,
        (
            'employee relations', 'workplace investigation',
            'investigations', 'corrective action',
            'progressive discipline', 'manager coaching',
            'conflict resolution', 'performance management',
            'employee complaints', 'workplace concerns',
            'employee engagement', 'management consultation',
            'workplace culture', 'employee experience',
            'employee development', 'training and development'
        ),
        16, 'Employee relations', reasons
    )

    score += category_points(
        text,
        (
            'manager support', 'advise managers',
            'coach managers', 'business partnership',
            'strategic partner', 'organizational effectiveness',
            'leadership consultation', 'workforce strategy'
        ),
        8, 'Manager and leadership support', reasons
    )

    # Talent acquisition is a complete job family, not a minor bonus.
    score += category_points(
        text,
        (
            'talent acquisition', 'full-cycle recruiting',
            'full cycle recruiting', 'full-cycle recruitment',
            'full cycle recruitment', 'corporate recruiter',
            'recruiter', 'recruiting', 'recruitment',
            'candidate sourcing', 'talent sourcing',
            'candidate pipeline', 'staffing agency',
            'requisition management', 'job requisitions',
            'candidate experience', 'talent pipeline'
        ),
        30, 'Talent acquisition and recruiting', reasons
    )

    score += category_points(
        text,
        (
            'time-to-hire', 'time to hire',
            'time-to-fill', 'time to fill',
            'recruiting metrics', 'recruitment metrics',
            'interview coordination', 'offer management',
            'applicant tracking', 'sourcing strategy',
            'recruiting strategy', 'hiring strategy',
            'workforce planning',
            'recruitment process', 'recruitment planning',
            'candidate screening', 'screening candidates',
            'hiring managers', 'outbound sourcing',
            'talent market insights', 'candidate engagement',
            'technical recruiting', 'talent attraction',
            'candidate pipeline development'
        ),
        15, 'Recruiting operations and hiring metrics', reasons
    )

    # Leave, accommodations and compliance.
    score += category_points(
        text,
        (
            'fmla', 'ada', 'leave administration',
            'leave management', 'accommodation',
            'interactive process', 'disability accommodation',
            'medical leave', 'protected leave'
        ),
        8, 'Leave and accommodation administration', reasons
    )

    # Benefits, learning and employee development.
    score += category_points(
        text,
        (
            'benefits administration', 'benefit administration',
            'benefits enrollment', 'open enrollment',
            'learning and development', 'employee training',
            'training programs', 'leadership development',
            'career development', 'workforce development'
        ),
        8, 'Benefits and employee development', reasons
    )

    # Employer-sponsored retirement plans are an employee benefits
    # specialty, including fiduciary and regulatory administration.
    score += category_points(
        text,
        (
            'retirement plan administration',
            'retirement plans', 'retirement plan',
            'employer-sponsored retirement',
            'defined benefit', 'defined contribution',
            '401(k)', '403(b)', 'pension administration',
            'fiduciary oversight', 'employee benefit laws',
            'erisa compliance'
        ),
        12, 'Retirement plans and benefits administration', reasons
    )

    # HRIS and recruiting technology.
    score += category_points(
        text,
        (
            'hris', 'adp', 'paycor', 'workday',
            'applicant tracking system', 'ats',
            'greenhouse', 'lever', 'applicantpro',
            'human resources information system',
            'hr technology', 'system implementation',
            'data integrity', 'hr reporting'
        ),
        7, 'HRIS and recruiting systems', reasons
    )

    # Compensation, reporting and workforce analysis.
    score += category_points(
        text,
        (
            'compensation', 'merit', 'wage analysis',
            'salary analysis', 'pay equity',
            'turnover', 'headcount', 'retention analysis',
            'workforce analytics', 'labor cost',
            'compensation analysis'
        ),
        6, 'Compensation and workforce analytics', reasons
    )

    # Operational and manufacturing experience.
    score += category_points(
        text,
        (
            'manufacturing', 'automotive', 'production',
            'hourly workforce', 'multi-site',
            'industrial', 'distribution center',
            'plant operations', 'blue collar workforce'
        ),
        4, 'Operational workforce experience', reasons
    )

    # Relevant professional credentials.
    if has_any(text, ('shrm-cp', 'shrm-scp', 'phr', 'sphr')):
        score += 3
        reasons.append('HR professional certification (3 points)')

    # Deprioritize only roles requiring extensive dedicated payroll processing.
    # General HR, payroll, and benefits experience is not treated as
    # dedicated payroll specialization.
    payroll_patterns = [
        r"(\d+)\+?\s+years?\s+(?:of\s+)?dedicated\s+payroll\s+processing",
        r"dedicated\s+payroll\s+processing.{0,35}?(\d+)\+?\s+years?"
    ]

    payroll_years = []
    for pattern in payroll_patterns:
        payroll_years.extend(
            int(value) for value in re.findall(pattern, text)
        )

    if payroll_years and max(payroll_years) >= 5:
        required_payroll_years = max(payroll_years)
        score -= 12
        gaps.append(
            f"Requires {required_payroll_years}+ years of dedicated payroll "
            "processing experience. Deprioritized because payroll is not a primary target."
        )
        reasons.append("Dedicated payroll specialization penalty (-12 points)")

    # HR experience requirements:
    # Use the lower endpoint of a stated range.
    # Under 6 years is eligible, exactly 6 is review, and 7+ is rejected.
    # Preferred experience alone does not trigger the rule.

    experience_text = text
    number_words = {
        "one": "1", "two": "2", "three": "3", "four": "4",
        "five": "5", "six": "6", "seven": "7", "eight": "8",
        "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
        "thirteen": "13", "fourteen": "14", "fifteen": "15",
        "sixteen": "16", "seventeen": "17", "eighteen": "18",
        "nineteen": "19", "twenty": "20"
    }
    for word, digit in number_words.items():
        experience_text = re.sub(
            rf"\b{word}\b", digit, experience_text, flags=re.I
        )

    experience_text = re.sub(
        r"\b(\d+)\s+or\s+more\s+years?\b",
        r"\1+ years", experience_text, flags=re.I
    )

    hr_experience_range_patterns = [
        r"(?<!\d)(\d+)\s*(?:-|–|to)\s*(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+)?(?:human resources|hr)\b",
        r"(?<!\d)(\d+)\s*(?:-|–|to)\s*(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+)?(?:experience|background)\s+(?:in|within)\s+(?:an?\s+)?(?:human resources|hr)\b",
        r"(?:human resources|hr)\s+(?:experience|background)\s+(?:of\s+)?(\d+)\s*(?:-|–|to)\s*(\d+)\s+years?['’]?",
        r"(?:human resources|hr)\s+(?:experience|background)\s*(?:[:\-]\s*)?(?:(?:required|is|minimum|at\s+least)\s*:?\s*)?\(?\s*(\d+)\s*(?:-|–|to)\s*(\d+)\s+years?['’]?(?=\s|[.,;:!?)]|$)",
    ]

    hr_experience_patterns = [
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+|related\s+)?(?:human resources|hr)\b",
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:progressive\s+|related\s+)?(?:experience|background)\s+(?:in|within|as)\s+(?:an?\s+)?(?:human resources|hr)\b",
        r"(\d+)\+?\s+years?['’]?\s+(?:of\s+)?(?:experience|background)\s+(?:leading|managing|overseeing|directing)\s+(?:hr|human resources)\b",
        r"(?:human resources|hr)\s+(?:experience|background)\s+(?:of\s+)?(?:at\s+least\s+|a\s+minimum\s+of\s+)?(\d+)\+?\s+years?['’]?",
    ]

    preferred_experience_terms = (
        "preferred", "preferably", "desired", "ideally",
        "a plus", "nice to have"
    )

    def experience_context(start, end):
        left = max(
            experience_text.rfind(mark, 0, start)
            for mark in (".", "!", "?", ";", ",", "\n")
        ) + 1
        right_candidates = [
            position for position in (
                experience_text.find(mark, end)
                for mark in (".", "!", "?", ";", ",", "\n")
            ) if position != -1
        ]
        right = min(right_candidates) if right_candidates else len(experience_text)
        clause = experience_text[left:right]
        clause = re.sub(r"\([^)]*\)", " ", clause)
        return clause.lower()

    required_hr_years = []
    experience_ranges = []

    for pattern in hr_experience_range_patterns:
        for match in re.finditer(pattern, experience_text, re.I):
            match_start, match_end = match.span()
            if any(match_start < old_end and match_end > old_start
                   for old_start, old_end in experience_ranges):
                continue
            if has_any(
                experience_context(match_start, match_end),
                preferred_experience_terms
            ):
                continue
            experience_ranges.append((match_start, match_end))
            required_hr_years.append(int(match.group(1)))

    for pattern in hr_experience_patterns:
        for match in re.finditer(pattern, experience_text, re.I):
            match_start, match_end = match.span()
            if any(match_start < range_end and match_end > range_start
                   for range_start, range_end in experience_ranges):
                continue
            if has_any(
                experience_context(match_start, match_end),
                preferred_experience_terms
            ):
                continue
            required_hr_years.append(int(match.group(1)))

    hard_hr_experience_reject = False

    if required_hr_years:
        required = max(required_hr_years)

        if required >= 7:
            hard_hr_experience_reject = True
            gaps.append(
                f'Posting requires {required}+ years of HR experience. '
                'This exceeds the current 6-year review ceiling.'
            )
            reasons.append('HR experience requirement exceeds the 6-year limit.')
        elif required == 6:
            gaps.append(
                'Posting requires 6 years of HR experience. '
                'Flagged for individual review.'
            )

    # Distinguish employer-side bargaining requirements from general
    # labor relations or experience working in a union environment.
    bargaining_terms = (
        'lead collective bargaining negotiations',
        'lead labor negotiations',
        'negotiate collective bargaining agreements',
        'negotiate labor agreements',
        'serve as chief negotiator',
        'chief labor negotiator'
    )

    if has_any(text, bargaining_terms):
        gaps.append(
            'Posting specifically requires leading or negotiating labor agreements. '
            'Employer-side bargaining experience is not established.'
        )

    degree_context = ' '.join(
        re.findall(r'[^.!?]*(?:degree|bachelor|master)[^.!?]*', text)
    )

    hr_degree_required = (
        'degree in human resources' in degree_context
        or 'degree in human resource management' in degree_context
        or 'hr degree required' in degree_context
    )

    accepted_alternative_fields = (
        'communications', 'psychology', 'business administration',
        'engineering', 'social science', 'or similar',
        'related field', 'equivalent experience'
    )

    if (
        hr_degree_required
        and not has_any(degree_context, accepted_alternative_fields)
    ):
        gaps.append(
            'Posting specifies an HR-related degree without clearly stating '
            'whether equivalent education or another field is accepted.'
        )

    if not title_matched and not has_any(title, (
        'human resources', 'hr ', 'people ',
        'talent', 'recruit'
    )):
        score = min(score, 45)
        gaps.append(
            'Job title does not clearly identify an HR, recruiting, '
            'employee relations or people role.'
        )

    score = max(0, min(100, score))

    # Standalone payroll processing roles are outside the user's target.
    # Payroll duties inside broader HR roles remain eligible.
    standalone_payroll_reject = (
        has_any(title, (
            'payroll specialist', 'payroll administrator',
            'payroll coordinator', 'payroll clerk',
            'payroll manager', 'payroll analyst'
        ))
        and not has_any(title, (
            'human resources', ' hr ', 'people',
            'talent', 'employee relations'
        ))
    )

    # A 7+ year required HR experience threshold is a hard rejection.
    if hard_hr_experience_reject or standalone_payroll_reject:
        decision = 'reject'
    elif gaps:
        decision = 'review'
    elif salary_status == 'overlap':
        decision = 'review'
    elif score >= 80:
        decision = 'strong_match'
    elif score >= 70:
        decision = 'qualified'
    elif score >= 58:
        decision = 'review'
    else:
        decision = 'reject'

    # Office and workplace experience titles without enough HR evidence
    # should not remain in the review queue as apparent HR opportunities.
    non_hr_adjacent_titles = (
        'office manager', 'administrative manager',
        'admin manager', 'office administrator',
        'workplace experience'
    )
    if (
        not title_matched
        and score < 58
        and has_any(title, non_hr_adjacent_titles)
    ):
        decision = 'reject'

    # Salary verification remains independent of qualification.
    if (
        not hard_hr_experience_reject
        and not standalone_payroll_reject
        and salary_status == 'verify'
        and (
            decision != 'reject'
            or (title_matched and score >= 40)
        )
    ):
        decision = 'salary_verification'

    return Evaluation(
        score, decision, salary_status, reasons, gaps
    )


def evaluation_dict(job):
    return asdict(evaluate_job(job))
