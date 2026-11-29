"""
Populate the database with a small, realistic dataset.

Distinct from `adminpanel/seeding.py`, which generates thousands of synthetic
rows inside a transaction and rolls them back so that query plans can be
measured. This command writes data that *stays*, so that someone who has just
cloned the project can open the application, run the sample queries and see
meaningful output instead of empty tables.

Every record is created through the ORM rather than by bulk insert, which
matters for two reasons. The post_save receiver that maintains the normalized
PinCode, Building and ApplicantProfile tables only fires on a real save, so
building this data exercises the same path the live application uses. And the
one certificate that is eligible is issued by calling the real issuance
service, so it passes the same gate an administrator's click would.

    python manage.py sampledata            # create
    python manage.py sampledata --clear    # remove what this command created
"""

from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from applicants.models import Application, ApplicationDocument
from officers.models import (ApplicationReview, Deficiency, DeficiencyRectification,
                             DocumentVerification, Inspection,
                             InspectionChecklistItem, InspectionReport,
                             OfficerProfile)

from adminpanel import services
from adminpanel.models import NOC, ApplicantProfile, Building

# Every account this command creates is named with this prefix, which is how
# --clear knows what belongs to it and what belongs to the real system.
SAMPLE_PREFIX = 'sample_'


class Command(BaseCommand):
    help = 'Create (or remove) a small realistic dataset for demonstration.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear', action='store_true',
            help='Delete the sample data instead of creating it.')

    def handle(self, *args, **options):
        # Honoured so the test suite, which runs this command at verbosity 0,
        # does not print a dataset summary between every assertion.
        self.verbosity = options.get('verbosity', 1)

        if options['clear']:
            self.clear()
            return

        if User.objects.filter(username__startswith=SAMPLE_PREFIX).exists():
            self.say('Sample data is already present. Run with --clear '
                     'first to rebuild it.', self.style.WARNING)
            self.summarise()
            return

        with transaction.atomic():
            self.create()

        self.say('\nSample data created.', self.style.SUCCESS)
        self.summarise()

    def say(self, message='', style=None):
        if self.verbosity:
            self.stdout.write(style(message) if style else message)

    # ------------------------------------------------------------------ build

    def create(self):
        officer_one = self.officer('sample_officer_ranjan', 'FO-101', 'Ranjan Verma',
                                   'Station Officer')
        officer_two = self.officer('sample_officer_kavita', 'FO-102', 'Kavita Nair',
                                   'Fire Safety Inspector')
        admin = self.user('sample_admin_deshmukh', 'Anil Deshmukh', is_staff=True)

        rakesh = self.user('sample_rakesh', 'Rakesh Agarwal')
        meena = self.user('sample_meena', 'Meena Iyer')
        farhan = self.user('sample_farhan', 'Farhan Qureshi')
        lata = self.user('sample_lata', 'Lata Deshpande')

        # --- 1. Just submitted, nothing done yet ---------------------------
        self.application(
            rakesh, 'Agarwal Textiles Godown', '14 Johri Bazaar', '302003',
            'Jaipur', 'Rajasthan', building_type='INDUSTRIAL',
            occupancy_type='STORAGE', floors=2, area='3200.00', year=2012,
            status='PENDING',
            purpose='New fire NOC for a textile storage godown.')

        # --- 2. A SECOND applicant at the SAME address ---------------------
        # Two applications, one building. This is the pair that demonstrates
        # what the normalized Building table is for: the address, pin code and
        # structural details are stored once and referenced twice.
        self.application(
            meena, 'Agarwal Textiles Godown', '14 Johri Bazaar', '302003',
            'Jaipur', 'Rajasthan', building_type='INDUSTRIAL',
            occupancy_type='STORAGE', floors=2, area='3200.00', year=2012,
            status='UNDER_REVIEW', application_type='RENEWAL',
            purpose='Renewal for the adjoining unit of the same godown.')

        # --- 3. Documents uploaded, one verified, one still pending --------
        under_review = self.application(
            farhan, 'Qureshi Medical Centre', '8 Tonk Road', '302015',
            'Jaipur', 'Rajasthan', building_type='HOSPITAL',
            occupancy_type='HEALTHCARE', floors=5, area='6400.00', year=2018,
            status='UNDER_REVIEW',
            purpose='New fire NOC for a 40-bed medical centre.')
        self.document(under_review, 'FIRE_SAFETY_PLAN', officer_one, 'VERIFIED')
        self.document(under_review, 'HYDRANT_LAYOUT', None, 'PENDING')
        ApplicationReview.objects.create(
            application=under_review, reviewed_by=officer_one,
            status='UNDER_REVIEW', recommendation='PENDING',
            officer_remarks='Awaiting the hydrant layout before scheduling a visit.')

        # --- 4. Inspection scheduled for a future date ---------------------
        scheduled = self.application(
            lata, 'Deshpande Residency', '22 Malviya Nagar', '302017',
            'Jaipur', 'Rajasthan', building_type='RESIDENTIAL',
            occupancy_type='RESIDENTIAL', floors=11, area='8800.00', year=2021,
            status='UNDER_INSPECTION',
            purpose='New fire NOC for an eleven-storey residential tower.')
        self.document(scheduled, 'ARCHITECTURAL_BLUEPRINT', officer_two, 'VERIFIED')
        Inspection.objects.create(
            application=scheduled, officer=officer_two,
            scheduled_date=timezone.localdate() + timedelta(days=6),
            scheduled_time=time(11, 0), status='SCHEDULED',
            location='22 Malviya Nagar, Jaipur')

        # --- 5. Inspected and failed: two deficiencies still open ----------
        deficient = self.application(
            rakesh, 'Agarwal Banquet Hall', '3 Civil Lines', '302006',
            'Jaipur', 'Rajasthan', building_type='COMMERCIAL',
            occupancy_type='ASSEMBLY', floors=3, area='5100.00', year=2009,
            status='DEFICIENT',
            purpose='New fire NOC for a banquet hall with 400 person capacity.')
        self.document(deficient, 'FIRE_SAFETY_PLAN', officer_one, 'VERIFIED')
        failed_visit = Inspection.objects.create(
            application=deficient, officer=officer_one,
            scheduled_date=timezone.localdate() - timedelta(days=21),
            scheduled_time=time(10, 30), status='COMPLETED',
            completed_at=timezone.now() - timedelta(days=21),
            location='3 Civil Lines, Jaipur')
        InspectionReport.objects.create(
            inspection=failed_visit, overall_result='REQUIRES_RECTIFICATION',
            general_observations='Escape route obstructed and alarm panel dead.',
            completed_at=timezone.now() - timedelta(days=21))
        self.checklist(failed_visit, {
            'EXITS_UNOBSTRUCTED': 'NON_COMPLIANT',
            'ALARM_FUNCTIONAL': 'NON_COMPLIANT',
            'EXTINGUISHER_AVAILABLE': 'COMPLIANT',
            'EMERGENCY_LIGHTING': 'COMPLIANT',
        })
        Deficiency.objects.create(
            application=deficient, inspection=failed_visit, reported_by=officer_one,
            title='Rear fire exit blocked by stored furniture',
            description='The rear exit on the ground floor is obstructed, leaving '
                        'one usable escape route for a hall of 400 people.',
            severity='CRITICAL', status='OPEN')
        Deficiency.objects.create(
            application=deficient, inspection=failed_visit, reported_by=officer_one,
            title='Fire alarm control panel not powering up',
            description='The panel shows no power. Detection coverage cannot be '
                        'confirmed until it is restored and tested.',
            severity='MAJOR', status='OPEN')

        # --- 6. The full happy path, ending in a real issued certificate ---
        approved = self.application(
            meena, 'Iyer Software Park', '5 Sitapura Industrial Area', '302022',
            'Jaipur', 'Rajasthan', building_type='COMMERCIAL',
            occupancy_type='BUSINESS', floors=7, area='12500.00', year=2019,
            status='APPROVED',
            purpose='New fire NOC for an IT office block.')
        self.document(approved, 'FIRE_SAFETY_PLAN', officer_two, 'VERIFIED')
        self.document(approved, 'EQUIPMENT_TEST_CERTIFICATE', officer_two, 'VERIFIED')
        first_visit = Inspection.objects.create(
            application=approved, officer=officer_two,
            scheduled_date=timezone.localdate() - timedelta(days=40),
            scheduled_time=time(9, 30), status='COMPLETED',
            completed_at=timezone.now() - timedelta(days=40),
            location='5 Sitapura Industrial Area, Jaipur')
        InspectionReport.objects.create(
            inspection=first_visit, overall_result='REQUIRES_RECTIFICATION',
            general_observations='Signage missing on two floors.',
            completed_at=timezone.now() - timedelta(days=40))
        # Raised, rectified, verified and closed — the deficiency lifecycle.
        fixed = Deficiency.objects.create(
            application=approved, inspection=first_visit, reported_by=officer_two,
            closed_by=officer_two,
            title='Directional escape signage missing on floors 4 and 5',
            description='Escape route signage absent on two floors.',
            severity='MINOR', status='CLOSED',
            resolved_at=timezone.now() - timedelta(days=25))
        DeficiencyRectification.objects.create(
            deficiency=fixed, submitted_by=meena,
            description='Photoluminescent signage installed on both floors.',
            reviewed_by=officer_two, status='ACCEPTED',
            reviewed_at=timezone.now() - timedelta(days=25),
            review_remarks='Verified on re-inspection.')
        second_visit = Inspection.objects.create(
            application=approved, officer=officer_two,
            scheduled_date=timezone.localdate() - timedelta(days=24),
            scheduled_time=time(9, 30), status='COMPLETED',
            completed_at=timezone.now() - timedelta(days=24),
            location='5 Sitapura Industrial Area, Jaipur')
        InspectionReport.objects.create(
            inspection=second_visit, overall_result='SATISFACTORY',
            general_observations='All previously noted items rectified.',
            completed_at=timezone.now() - timedelta(days=24))
        self.checklist(second_visit, {
            'EXITS_UNOBSTRUCTED': 'COMPLIANT',
            'ALARM_FUNCTIONAL': 'COMPLIANT',
            'SAFETY_SIGNAGE': 'COMPLIANT',
            'OVERALL_COMPLIANCE': 'COMPLIANT',
        })
        ApplicationReview.objects.create(
            application=approved, reviewed_by=officer_two,
            status='DOCUMENTS_VERIFIED', recommendation='RECOMMENDED_FOR_APPROVAL',
            recommended_by=officer_two, recommended_at=timezone.now() - timedelta(days=23),
            officer_remarks='All deficiencies closed. Recommended for approval.')
        # Through the real service, so the eligibility gate is actually exercised.
        services.issue_noc(approved, actor=admin,
                           remarks='Issued after satisfactory re-inspection.')

        # --- 7. A certificate that has already lapsed ----------------------
        lapsed = self.application(
            farhan, 'Qureshi Cold Storage', '19 Sanganer Road', '302029',
            'Jaipur', 'Rajasthan', building_type='INDUSTRIAL',
            occupancy_type='STORAGE', floors=1, area='2400.00', year=2005,
            status='NOC_ISSUED',
            purpose='Fire NOC for a cold storage warehouse.')
        self.certificate(lapsed, admin, year=2024,
                         issued_days_ago=430, valid_days=365,
                         remarks='Historic certificate, validity now lapsed.')

        # --- 8. A certificate the department withdrew ----------------------
        withdrawn = self.application(
            lata, 'Deshpande Convention Centre', '41 Ajmer Road', '302019',
            'Jaipur', 'Rajasthan', building_type='COMMERCIAL',
            occupancy_type='ASSEMBLY', floors=4, area='9900.00', year=2016,
            status='NOC_ISSUED',
            purpose='Fire NOC for a convention centre.')
        revoked = self.certificate(withdrawn, admin, year=2025,
                                   issued_days_ago=200, valid_days=365,
                                   remarks='Withdrawn after an unsafe alteration.')
        revoked.status = NOC.STATUS_REVOKED
        revoked.save(update_fields=['status'])

        # The lapsed certificate above is still marked ACTIVE, because a
        # certificate expires by the calendar moving rather than by anything
        # happening in the system. Running the real sweep leaves the data in
        # the state the scheduled job would leave it in.
        services.expire_due_certificates(actor=admin)

    # ----------------------------------------------------------- small makers

    def user(self, username, full_name, is_staff=False):
        """
        An account with no usable password.

        Sample data should not ship with credentials that work. Anyone who
        needs to sign in as one of these sets a password themselves with
        `manage.py changepassword`.
        """
        first, _, last = full_name.partition(' ')
        account = User.objects.create_user(
            username=username, email=f'{username}@example.invalid',
            first_name=first, last_name=last, is_staff=is_staff)
        account.set_unusable_password()
        account.save(update_fields=['password'])
        return account

    def officer(self, username, officer_id, full_name, designation):
        account = self.user(username, full_name)
        OfficerProfile.objects.create(
            user=account, officer_id=officer_id, designation=designation,
            badge_number=officer_id.replace('FO-', 'B'), phone='9810000000')
        return account

    def application(self, applicant, building_name, address, pin_code, city,
                    state, *, building_type, occupancy_type, floors, area, year,
                    status, purpose, application_type='NEW_NOC'):
        return Application.objects.create(
            applicant=applicant,
            full_name=applicant.get_full_name(),
            email=applicant.email,
            mobile_number='9820000000',
            building_name=building_name,
            building_type=building_type,
            building_address=address,
            city=city,
            state=state,
            pin_code=pin_code,
            num_floors=floors,
            builtup_area=Decimal(area),
            year_construction=year,
            occupancy_type=occupancy_type,
            application_type=application_type,
            purpose=purpose,
            status=status)

    def document(self, application, document_type, verifier, status):
        document = ApplicationDocument.objects.create(
            application=application, document_type=document_type,
            document_name=f'{document_type.lower()}.pdf',
            file=f'documents/{document_type.lower()}.pdf')
        DocumentVerification.objects.create(
            document=document, verified_by=verifier, status=status,
            verified_at=timezone.now() if status != 'PENDING' else None,
            officer_remarks='Checked against the submitted plan.'
            if status == 'VERIFIED' else '')
        return document

    def checklist(self, inspection, items):
        for item_type, status in items.items():
            InspectionChecklistItem.objects.create(
                inspection=inspection, item_type=item_type, status=status)

    def certificate(self, application, admin, *, year, issued_days_ago,
                    valid_days, remarks):
        """
        A certificate written directly, for histories the workflow cannot
        reproduce today: one issued two years ago, and one later revoked.
        The digest is computed exactly as the issuance service computes it,
        so these records verify like any other.
        """
        issued_at = timezone.now() - timedelta(days=issued_days_ago)
        valid_from = issued_at.date()
        noc = NOC.objects.create(
            application=application,
            noc_number=NOC.next_number(year),
            status=NOC.STATUS_ACTIVE,
            issued_at=issued_at,
            valid_from=valid_from,
            valid_until=valid_from + timedelta(days=valid_days),
            issued_by=admin,
            issued_by_label=admin.get_full_name(),
            remarks=remarks)
        noc.integrity_hash = noc.compute_integrity_hash()
        noc.save(update_fields=['integrity_hash'])
        return noc

    # ------------------------------------------------------------------ clear

    def clear(self):
        """
        Remove what this command created.

        Audit entries are deliberately left behind. The log is append-only by
        design — deleting the record of what happened because the subject was
        removed would defeat the point of keeping it.
        """
        accounts = User.objects.filter(username__startswith=SAMPLE_PREFIX)
        applications = Application.objects.filter(applicant__in=accounts)

        counts = {
            'certificates': NOC.objects.filter(application__in=applications).count(),
            'applications': applications.count(),
            'accounts': accounts.count(),
        }

        with transaction.atomic():
            applications.delete()
            ApplicantProfile.objects.filter(user__in=accounts).delete()
            accounts.delete()
            # Buildings left with no applications are now orphans.
            counts['buildings'] = Building.objects.filter(
                applications__isnull=True).delete()[0]

        for label, number in counts.items():
            self.say(f'  removed {number} {label}')
        self.say('Sample data cleared. Audit entries were kept.',
                 self.style.SUCCESS)

    # --------------------------------------------------------------- reporting

    def summarise(self):
        rows = [
            ('Sample accounts', User.objects.filter(
                username__startswith=SAMPLE_PREFIX).count()),
            ('Applications', Application.objects.count()),
            ('Normalized buildings', Building.objects.count()),
            ('Normalized applicant profiles', ApplicantProfile.objects.count()),
            ('Documents', ApplicationDocument.objects.count()),
            ('Inspections', Inspection.objects.count()),
            ('Deficiencies', Deficiency.objects.count()),
            ('Certificates', NOC.objects.count()),
        ]
        width = max(len(label) for label, _ in rows)
        self.say('')
        for label, number in rows:
            self.say(f'  {label:<{width}}  {number:>4}')

        live = NOC.objects.exclude(status=NOC.STATUS_REVOKED).order_by('noc_number')
        if live:
            self.say('\n  Certificates on record:')
            for noc in NOC.objects.order_by('noc_number'):
                self.say(
                    f'    {noc.noc_number}  {noc.status:<8} '
                    f'valid to {noc.valid_until}  code {noc.short_verification_code}')
