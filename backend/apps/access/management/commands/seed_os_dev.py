"""
DEVELOPMENT MOCK DATA for Click Business OS. Refuses to run unless DEBUG (or tests).

    python manage.py seed_os_dev

Creates the Click organization structure, departments, designations, employees and one persona per role so the
permission system can be tried end to end (sign in on the OS login screen with 'Development personas', or with the
email + the printed development password). Repeatable: rows are upserted by natural keys.
"""

import os
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import RequestFactory
from django.utils import timezone

from apps.access.defaults import install
from apps.access.models import AccountKind, OSAccount, Role, RoleAssignment
from apps.organization.models import Department, Organization, OrgUnit, Team
from apps.people.models import Designation, Employee
from apps.users.models import User

DEV_PASSWORD = os.environ.get("CLICK_OS_DEV_PASSWORD", "ClickOS-dev-2026!")

UNITS = [  # code, name, type, parent code, city
    ("IN", "Click India", "business_unit", None, ""),
    ("SOUTH", "South India", "region", "IN", ""),
    ("TG", "Telangana", "state", "SOUTH", ""),
    ("HYD", "Hyderabad", "city", "TG", "Hyderabad"),
    ("HYD-BR", "Hyderabad Branch", "branch", "HYD", "Hyderabad"),
    ("CORP", "Click Corporate Office", "office", "HYD", "Hyderabad"),
    ("AP", "Andhra Pradesh", "state", "SOUTH", ""),
    ("VJA", "Vijayawada", "city", "AP", "Vijayawada"),
    ("VJA-WH", "Vijayawada Warehouse", "warehouse", "VJA", "Vijayawada"),
    ("NORTH", "North India", "region", "IN", ""),
    ("DL", "Delhi", "state", "NORTH", ""),
    ("NDL", "New Delhi", "city", "DL", "New Delhi"),
    ("DEL-BR", "Delhi Branch", "branch", "NDL", "New Delhi"),
]
DEPARTMENTS = [("LEAD", "Leadership"), ("FIN", "Finance"), ("HR", "People & HR"), ("OPS", "Operations"),
               ("PTN", "Partner Management"), ("TECH", "Technology"), ("CX", "Customer Experience"), ("PROC", "Procurement"), ("SALES", "Sales & Commerce"), ("MKT", "Marketing"), ("LEG", "Legal")]
DESIGNATIONS = [("CEO", "Chief Executive Officer", 10), ("HEAD", "Head of Department", 8), ("MGR", "Manager", 6),
                ("ENG", "Engineer", 4), ("EXEC", "Executive", 3)]
PERSONAS = [  # email, name, employee id, designation, department, unit, roles [(role, anchor unit)], manager email, persona label
    ("ananya.rao@click.dev", "Ananya Rao", "EMP-000001", "CEO", "LEAD", "CORP", [("executive", None)], None, "CEO / Executive"),
    ("vikram.shah@click.dev", "Vikram Shah", "EMP-000002", "HEAD", "TECH", "CORP", [("os-admin", None)], "ananya.rao@click.dev", "System Administrator"),
    ("priya.menon@click.dev", "Priya Menon", "EMP-000003", "HEAD", "FIN", "CORP", [("finance-head", None), ("legal-finance-approver", None)], "ananya.rao@click.dev", "Finance Head"),
    ("karthik.reddy@click.dev", "Karthik Reddy", "EMP-000004", "MGR", "FIN", "HYD-BR", [("finance-manager", None)], "priya.menon@click.dev", "Finance Manager - South"),
    ("sneha.iyer@click.dev", "Sneha Iyer", "EMP-000005", "HEAD", "HR", "CORP", [("hr-manager", None)], "ananya.rao@click.dev", "HR Manager"),
    ("rahul.verma@click.dev", "Rahul Verma", "EMP-000006", "HEAD", "OPS", "CORP", [("operations-manager", None), ("inventory-director", None), ("supply-chain-director", None),
                                                                                  ("ops-director", None), ("legal-business-approver", None)], "ananya.rao@click.dev",
     "Operations Manager"),
    ("meera.nair@click.dev", "Meera Nair", "EMP-000007", "MGR", "PTN", "CORP", [("partner-manager", None)], "rahul.verma@click.dev", "Partner Manager"),
    ("arjun.kumar@click.dev", "Arjun Kumar", "EMP-000008", "MGR", "OPS", "HYD-BR", [("branch-manager", None), ("branch-operator", None)], "rahul.verma@click.dev", "Branch Manager - Hyderabad"),
    ("divya.patel@click.dev", "Divya Patel", "EMP-000009", "EXEC", "OPS", "HYD-BR", [], "arjun.kumar@click.dev", "Employee - Hyderabad"),
    ("rohit.gupta@click.dev", "Rohit Gupta", "EMP-000010", "EXEC", "OPS", "DEL-BR", [], "rahul.verma@click.dev", "Employee - Delhi"),
    ("farah.khan@click.dev", "Farah Khan", "EMP-000011", "MGR", "FIN", "CORP", [("auditor", None)], "priya.menon@click.dev", "Internal Auditor"),
    ("neha.joshi@click.dev", "Neha Joshi", "EMP-000012", "EXEC", "HR", "CORP", [("recruiter", None)], "sneha.iyer@click.dev", "Recruiter"),
    ("imran.sheikh@click.dev", "Imran Sheikh", "EMP-000013", "MGR", "HR", "HYD-BR", [("hr-business-partner", None)], "sneha.iyer@click.dev", "HR Business Partner - South"),
    ("lakshmi.rao@click.dev", "Lakshmi Rao", "EMP-000014", "EXEC", "OPS", "HYD-BR", [], "arjun.kumar@click.dev", "Employee - Hyderabad 2"),
    ("suresh.pillai@click.dev", "Suresh Pillai", "EMP-000015", "EXEC", "FIN", "CORP", [("accountant", None), ("payables-executive", None)],
     "priya.menon@click.dev", "Accountant"),
    ("anita.desai@click.dev", "Anita Desai", "EMP-000016", "MGR", "FIN", "CORP", [("treasury-manager", None), ("financial-controller", None), ("project-finance", None)],
     "priya.menon@click.dev", "Treasury & Controller"),
    ("kabir.malhotra@click.dev", "Kabir Malhotra", "EMP-000017", "HEAD", "PROC", "CORP", [("procurement-manager", None)], "ananya.rao@click.dev",
     "Procurement Manager"),
    ("pooja.shah@click.dev", "Pooja Shah", "EMP-000018", "EXEC", "PROC", "CORP", [("buyer", None), ("category-manager", None)], "kabir.malhotra@click.dev",
     "Buyer & Category Manager"),
    ("ravi.kumar@click.dev", "Ravi Kumar", "EMP-000019", "EXEC", "OPS", "HYD-BR", [("receiving-officer", None), ("quality-inspector", None),
                                                                              ("receiving-operator", None), ("picker-packer", None)],
     "arjun.kumar@click.dev", "Receiving & Quality"),
    ("sana.qureshi@click.dev", "Sana Qureshi", "EMP-000020", "MGR", "OPS", "CORP", [("inventory-controller", None)], "rahul.verma@click.dev",
     "Inventory Controller"),
    ("manoj.yadav@click.dev", "Manoj Yadav", "EMP-000021", "MGR", "OPS", "HYD-BR", [("warehouse-manager", None), ("dispatch-operator", None)],
     "arjun.kumar@click.dev", "Warehouse Manager - Hyderabad"),
    ("nisha.verma@click.dev", "Nisha Verma", "EMP-000022", "EXEC", "OPS", "DEL-BR", [("warehouse-supervisor", None)], "rahul.verma@click.dev",
     "Warehouse Supervisor - Delhi"),
    ("deepa.menon@click.dev", "Deepa Menon", "EMP-000023", "HEAD", "OPS", "CORP", [("supply-chain-manager", None)], "rahul.verma@click.dev",
     "Supply Chain Manager"),
    ("kiran.rao@click.dev", "Kiran Rao", "EMP-000024", "EXEC", "OPS", "HYD-BR", [("dispatcher", None), ("delivery-operator", None), ("ops-coordinator", None)], "manoj.yadav@click.dev",
     "Dispatcher - Hyderabad"),
    ("omar.siddiqui@click.dev", "Omar Siddiqui", "EMP-000025", "EXEC", "PTN", "CORP", [("onboarding-officer", None)], "meera.nair@click.dev",
     "Partner Onboarding Officer"),
    ("tanvi.joshi@click.dev", "Tanvi Joshi", "EMP-000026", "MGR", "PROC", "CORP", [("supplier-relationship-manager", None), ("contract-manager", None)], "kabir.malhotra@click.dev",
     "Supplier Relationship Manager"),
    ("aditya.sen@click.dev", "Aditya Sen", "EMP-000027", "HEAD", "SALES", "CORP", [("sales-director", None), ("legal-business-approver", None)], "ananya.rao@click.dev",
     "Sales & Commerce Director"),
    ("maya.krishnan@click.dev", "Maya Krishnan", "EMP-000028", "MGR", "SALES", "HYD-BR", [("sales-manager", None)], "aditya.sen@click.dev",
     "Sales Manager - Hyderabad"),
    ("varun.nair@click.dev", "Varun Nair", "EMP-000029", "EXEC", "SALES", "HYD-BR", [("sales-executive", None)], "maya.krishnan@click.dev",
     "Sales Executive - Hyderabad"),
    ("isha.kapoor@click.dev", "Isha Kapoor", "EMP-000030", "MGR", "SALES", "CORP", [("pricing-manager", None), ("commerce-manager", None)],
     "aditya.sen@click.dev", "Pricing & Commerce Manager"),
    ("rhea.das@click.dev", "Rhea Das", "EMP-000031", "HEAD", "CX", "CORP", [("crm-director", None)], "ananya.rao@click.dev", "Customer / CRM Director"),
    ("gaurav.mehta@click.dev", "Gaurav Mehta", "EMP-000032", "MGR", "CX", "CORP", [("crm-manager", None)], "rhea.das@click.dev", "CRM Manager"),
    ("zoya.ahmed@click.dev", "Zoya Ahmed", "EMP-000033", "MGR", "CX", "CORP", [("privacy-officer", None), ("legal-privacy-approver", None)], "rhea.das@click.dev", "Privacy Officer"),
    ("neel.bose@click.dev", "Neel Bose", "EMP-000034", "EXEC", "SALES", "CORP", [("customer-success-manager", None)], "aditya.sen@click.dev",
     "Customer Success Manager"),
    ("farhan.ali@click.dev", "Farhan Ali", "EMP-000035", "HEAD", "OPS", "CORP", [("network-director", None)], "rahul.verma@click.dev",
     "Locations & Network Director"),
    ("ritu.sharma@click.dev", "Ritu Sharma", "EMP-000036", "MGR", "OPS", "CORP", [("location-manager", None), ("location-compliance", None)],
     "farhan.ali@click.dev", "Location Master Manager"),
    ("sunita.rao@click.dev", "Sunita Rao", "EMP-000037", "MGR", "OPS", "HYD-BR", [("ops-manager", None)], "rahul.verma@click.dev",
     "Operations Manager - Hyderabad"),
    ("vijay.kumar@click.dev", "Vijay Kumar", "EMP-000038", "EXEC", "OPS", "HYD-BR", [("field-operator", None)], "sunita.rao@click.dev",
     "Field Operator - Hyderabad"),
    ("leela.george@click.dev", "Leela George", "EMP-000039", "MGR", "OPS", "CORP", [("quality-manager", None)], "rahul.verma@click.dev", "Quality Manager"),
    ("nandini.iyer@click.dev", "Nandini Iyer", "EMP-000040", "HEAD", "MKT", "CORP", [("marketing-director", None)], "ananya.rao@click.dev", "Marketing Director"),
    ("arun.pillai@click.dev", "Arun Pillai", "EMP-000041", "MGR", "MKT", "CORP", [("campaign-manager", None)], "nandini.iyer@click.dev", "Campaign Manager"),
    ("sara.khan@click.dev", "Sara Khan", "EMP-000042", "MGR", "MKT", "CORP", [("content-manager", None)], "nandini.iyer@click.dev", "Content & Brand Manager"),
    ("dev.malhotra@click.dev", "Dev Malhotra", "EMP-000043", "MGR", "MKT", "CORP", [("ads-manager", None), ("marketing-analyst", None)], "nandini.iyer@click.dev",
     "Advertising Manager"),
    ("kavya.reddy@click.dev", "Kavya Reddy", "EMP-000044", "HEAD", "TECH", "CORP", [("pmo-director", None)], "ananya.rao@click.dev", "PMO Director"),
    ("nikhil.jain@click.dev", "Nikhil Jain", "EMP-000045", "MGR", "TECH", "CORP", [("project-manager", None)], "kavya.reddy@click.dev", "Project Manager"),
    ("tara.singh@click.dev", "Tara Singh", "EMP-000046", "ENG", "TECH", "CORP", [("project-contributor", None)], "nikhil.jain@click.dev", "Project Contributor"),
    ("rehana.mirza@click.dev", "Rehana Mirza", "EMP-000047", "HEAD", "LEG", "CORP", [("general-counsel", None)], "ananya.rao@click.dev", "General Counsel"),
    ("aman.verma@click.dev", "Aman Verma", "EMP-000048", "MGR", "LEG", "CORP", [("legal-counsel", None)], "rehana.mirza@click.dev", "Legal Counsel"),
]


class Command(BaseCommand):
    help = "Load DEVELOPMENT Business OS data (organization, employees, role personas). DEVELOPMENT ONLY."

    def handle(self, *args, **opts):
        if not (settings.DEBUG or settings.TESTING):
            raise CommandError("seed_os_dev only runs with DJANGO_DEBUG=true. It must never run against production.")
        with transaction.atomic():
            org = self.seed()
        self.stdout.write(self.style.SUCCESS(f"Business OS dev data ready for {org.name}."))
        self.stdout.write(f"  Sign in at http://localhost:5177 with 'Development personas', or any persona email + password {DEV_PASSWORD} (dev only).")
        for email, name, *_rest, label in PERSONAS:
            self.stdout.write(f"  {label:<28} {name:<16} {email}")

    def seed(self) -> Organization:
        org, _ = Organization.objects.get_or_create(code="click", defaults={"name": "Click", "legal_name": "Click Technologies Pvt Ltd"})
        roles = install(org)
        units: dict[str, OrgUnit] = {}
        for code, name, kind, parent, city in UNITS:
            u = OrgUnit.objects.filter(organization=org, code=code).first() or OrgUnit(organization=org, code=code)
            u.name, u.unit_type, u.parent, u.city = name, kind, units.get(parent), city
            u.save()
            units[code] = u
        depts = {}
        for code, name in DEPARTMENTS:
            depts[code], _ = Department.objects.update_or_create(organization=org, code=code, defaults={"name": name})
        hyd_ops, _ = Team.objects.update_or_create(department=depts["OPS"], code="HYD-OPS", defaults={"name": "Hyderabad Operations", "org_unit": units["HYD-BR"]})
        desig = {}
        for code, name, grade in DESIGNATIONS:
            desig[code], _ = Designation.objects.update_or_create(organization=org, code=code, defaults={"name": name, "grade": grade})

        people: dict[str, User] = {}
        for email, name, emp_id, d_code, dept, unit, role_specs, mgr, label in PERSONAS:
            user = User.objects.filter(email__iexact=email).first() or User.objects.create_user(email, DEV_PASSWORD, full_name=name)
            if not user.has_usable_password():
                user.set_password(DEV_PASSWORD)
                user.save()
            emp, _ = Employee.objects.update_or_create(organization=org, employee_id=emp_id, defaults={
                "user": user, "full_name": name, "work_email": email, "designation": desig[d_code], "department": depts[dept],
                "org_unit": units[unit], "team": hyd_ops if unit == "HYD-BR" and dept == "OPS" else None,
                "manager": Employee.objects.filter(user__email=mgr).first() if mgr else None,
                "joined_on": date(2025, 11, 20) if emp_id in ("EMP-000001", "EMP-000002", "EMP-000005") else
                             timezone.now().date() - timedelta(days=12) if emp_id == "EMP-000010" else
                             timezone.now().date() - timedelta(days=150) if emp_id == "EMP-000014" else date(2026, 1, 5),
                "status": "probation" if emp_id == "EMP-000014" else "active",
                "probation_end_on": timezone.now().date() + timedelta(days=20) if emp_id == "EMP-000014" else None})
            acct, created = OSAccount.objects.get_or_create(user=user, defaults={"organization": org, "kind": AccountKind.EMPLOYEE,
                                                                                 "status": OSAccount.Status.ACTIVE})
            acct.status = OSAccount.Status.ACTIVE
            acct.preferences = {**(acct.preferences or {}), "dev_persona": label}
            if created:
                acct.onboarding_completed_at = timezone.now() if emp_id != "EMP-000009" else None  # Divya shows first-login onboarding
            acct.save()
            for key in ["employee"] + [r for r, _ in role_specs]:
                role = roles.get(key) or Role.objects.get(organization=org, key=key)  # module roles (finance, procurement) come from their installers
                RoleAssignment.objects.get_or_create(user=user, role=role, is_active=True, defaults={"note": "Development seed"})
            people[email] = user

        self._samples(org, people)
        self._hr(org, people, depts, units, desig)
        install(org)  # second pass links module data (e.g. finance cost centers) to the departments created above
        self._finance(org, people, depts)
        self._procurement(org, people)
        self._inventory(org, people, units)
        self._supply_chain(org, people)
        self._relationships(org, people)
        self._sales(org, people)
        self._crm(org, people)
        self._locations(org, people)
        self._operations(org, people)
        self._marketing(org, people)
        self._projects(org, people)
        self._legal(org, people)
        return org

    def _projects(self, org, people):
        """DEVELOPMENT projects: objectives -> initiatives -> 3 portfolios / 5 programs -> 12 projects in different states with
        a WBS (60+ work items), dependencies, baselines, gates, RAID, a change request, time and a status report. Labelled dev data."""
        from apps.projects import core as pc
        from apps.projects import plan as pp
        from apps.projects.models import (Benefit, ChangeRequest, Dependency, Initiative, Lesson, Objective, Portfolio, Program, Project, ProjectIssue,
                                          ProjectMember, ProjectRisk, StatusReport, Task, Timesheet)

        if Project.objects.filter(organization=org).exists():
            return
        u = people.get
        today = timezone.localdate()
        n = lambda key: pc.num(org, key)  # noqa: E731
        objs = [Objective.objects.create(organization=org, number=n("prj_objective"), title=t, measure=m, unit=un, baseline=b, target=tg, owner=u(o), status="active",
                                         due_on=date(today.year, 12, 31))
                for t, m, un, b, tg, o in (("Grow into 5 new cities", "Cities live", "cities", 2, 7, "ananya.rao@click.dev"),
                                           ("Faster partner go-live", "Days to go-live", "days", 30, 14, "meera.nair@click.dev"),
                                           ("Reduce cost to serve", "Cost per order", "INR", 48, 40, "priya.menon@click.dev"))]
        ini = []
        for t, o, ob in (("City expansion 2027", "ananya.rao@click.dev", 0), ("Partner experience", "meera.nair@click.dev", 1), ("Operational excellence", "rahul.verma@click.dev", 2)):
            i = Initiative.objects.create(organization=org, number=n("prj_initiative"), title=t, owner=u(o), sponsor=u("ananya.rao@click.dev"), status="active")
            i.objectives.set([objs[ob]])
            ini.append(i)
        pfs = [Portfolio.objects.create(organization=org, number=n("prj_portfolio"), title=t, theme=th, manager=u("kavya.reddy@click.dev"), initiative=ini[k])
               for t, th, k in (("Growth", "Expansion & launches", 0), ("Platform & technology", "Product and systems", 1), ("Operations & compliance", "Efficiency and control", 2))]
        prgs = [Program.objects.create(organization=org, number=n("prj_program"), title=t, portfolio=pfs[k], initiative=ini[k], manager=u(m),
                                       sponsor=u("ananya.rao@click.dev"), status="active")
                for t, k, m in (("South India expansion", 0, "nikhil.jain@click.dev"), ("North India expansion", 0, "nikhil.jain@click.dev"),
                                ("Partner platform", 1, "kavya.reddy@click.dev"), ("Cost to serve", 2, "rahul.verma@click.dev"),
                                ("Compliance readiness", 2, "kavya.reddy@click.dev"))]
        hyd = OrgUnit.objects.filter(organization=org, code="HYD-BR").first()
        corp = OrgUnit.objects.filter(organization=org, code="CORP").first()
        specs = [  # title, type, program, status, start offset (days), length, budget, manager, sponsor, confidential
            ("Chennai branch launch", "launch", 0, "active", -40, 90, 2500000, "nikhil.jain@click.dev", "ananya.rao@click.dev", False),
            ("Bengaluru dark store", "expansion", 0, "at_risk", -60, 100, 4200000, "nikhil.jain@click.dev", "ananya.rao@click.dev", False),
            ("Delhi NCR hub", "expansion", 1, "planned", 10, 120, 5000000, "nikhil.jain@click.dev", "ananya.rao@click.dev", False),
            ("Partner self-onboarding portal", "software", 2, "active", -30, 75, 1800000, "kavya.reddy@click.dev", "meera.nair@click.dev", False),
            ("Partner payouts v2", "technology", 2, "draft", 30, 60, 900000, "kavya.reddy@click.dev", "priya.menon@click.dev", False),
            ("Route optimisation pilot", "process_improvement", 3, "active", -20, 45, 600000, "rahul.verma@click.dev", "rahul.verma@click.dev", False),
            ("Packaging cost reduction", "process_improvement", 3, "completed", -120, 60, 300000, "rahul.verma@click.dev", "priya.menon@click.dev", False),
            ("Food safety certification", "compliance", 4, "active", -15, 60, 400000, "kavya.reddy@click.dev", "rahul.verma@click.dev", False),
            ("Data protection readiness", "compliance", 4, "on_hold", -50, 90, 700000, "kavya.reddy@click.dev", "ananya.rao@click.dev", False),
            ("Annual partner summit", "event", None, "proposed", 45, 30, 1200000, "nikhil.jain@click.dev", "meera.nair@click.dev", False),
            ("Acquisition due diligence", "strategic", None, "active", -10, 40, None, "kavya.reddy@click.dev", "ananya.rao@click.dev", True),
            ("Warehouse safety refit", "capital", 3, "closed", -200, 80, 800000, "rahul.verma@click.dev", "rahul.verma@click.dev", False),
        ]
        team = ["tara.singh@click.dev", "divya.patel@click.dev", "lakshmi.rao@click.dev", "vijay.kumar@click.dev"]
        phases = (("Plan", 0.0, 0.2), ("Prepare", 0.2, 0.6), ("Deliver", 0.6, 0.9), ("Close", 0.9, 1.0))
        made = []
        for i, (title, ptype, prog, status, off, length, budget, mgr, spon, conf) in enumerate(specs):
            start = today + timedelta(days=off)
            p = Project.objects.create(
                organization=org, number=n("prj_project"), title=title, project_type=ptype, program=prgs[prog] if prog is not None else None,
                portfolio=prgs[prog].portfolio if prog is not None else pfs[0], initiative=prgs[prog].initiative if prog is not None else None,
                objective=objs[0 if ptype in ("launch", "expansion", "event") else 1 if ptype in ("software", "technology", "strategic") else 2],
                business_problem=f"[DEV DATA] Why: {title.lower()} is needed to meet the objective.", business_objective=f"Deliver {title.lower()} on time and on budget.",
                sponsor=u(spon), manager=u(mgr), business_owner=u(spon), benefits_owner=u(spon), org_unit=hyd if i < 2 else corp,
                scope_in=["Plan, build and hand over"], scope_out=["Ongoing operations after handover"], success_criteria=["Live by the planned end date", "Within approved budget"],
                starts_on=start, ends_on=start + timedelta(days=length), budget_planned=budget or 0, budget_approved=(budget or 0) if status not in ("draft", "proposed") else 0,
                budget_not_applicable=budget is None, forecast=(Decimal(budget) * Decimal("1.12") if status == "at_risk" else Decimal(budget)) if budget else None,
                priority="high" if i < 4 else "medium", scores={"strategic": 5 - i % 3, "customer": 3 + i % 2, "urgency": 3}, confidential=conf,
                status=status, stage_gate=0 if status in ("draft", "proposed") else 3, progress_model="weighted", created_by=u(mgr),
                actual_start=start if status not in ("draft", "proposed", "planned") else None,
                actual_end=start + timedelta(days=length) if status == "closed" else None, health_override="amber" if status == "at_risk" else "")
            p.priority_score = pc.score(p)["score"]
            p.save(update_fields=["priority_score"])
            for who, role, alloc in ((mgr, "manager", 50), (spon, "sponsor", 0), (team[i % 4], "contributor", 60), (team[(i + 1) % 4], "contributor", 40)):
                ProjectMember.objects.get_or_create(project=p, user=u(who), defaults={"role": role, "allocation_pct": alloc})
            prev = None
            for k, (ph, a, b) in enumerate(phases):
                parent = Task.objects.create(organization=org, project=p, number=n("prj_task"), kind="phase", title=ph, owner=u(mgr), sort=k * 100,
                                             starts_on=start + timedelta(days=int(length * a)), due_on=start + timedelta(days=int(length * b)), status="in_progress")
                for j, (tt, kind) in enumerate(((f"{ph}: core work", "task"), (f"{ph}: review", "review" if k else "decision"),
                                                (f"{ph} deliverable", "deliverable") if k in (1, 2) else (f"{ph} sign-off", "milestone"))):
                    s = start + timedelta(days=int(length * a) + j * 3)
                    due = min(s + timedelta(days=max(3, int(length * (b - a)) - j * 3)), start + timedelta(days=length))
                    done = status in ("completed", "closed") or due < today - timedelta(days=5)
                    t = Task.objects.create(
                        organization=org, project=p, parent=parent, number=n("prj_milestone" if kind == "milestone" else "prj_task"), kind=kind, title=tt,
                        owner=u(mgr), assignee=u(team[(i + j) % 4]), reviewer=u(mgr) if kind == "deliverable" else None, sort=k * 100 + j + 1,
                        starts_on=s, due_on=due, estimate_hours=16 + 8 * j, status="completed" if done else "in_progress" if s <= today else "assigned",
                        progress=100 if done else 40 if s <= today else 0, acceptance_criteria=["Reviewed by the project manager", "Evidence attached"] if kind == "deliverable" else [],
                        deliverable_status=("accepted" if done else "draft") if kind == "deliverable" else "", in_baseline=status not in ("draft", "proposed"),
                        completed_at=timezone.now() if done else None)
                    if prev is not None and j == 0:
                        Dependency.objects.get_or_create(predecessor=prev, successor=t, defaults={"organization": org, "kind": "fs"})
                    prev = t
            if status not in ("draft", "proposed"):
                pc.ensure_gates(p)
                pc.make_baseline(p, "Approved plan (dev data)", u(mgr))
                for g in p.gates.filter(sequence__lte=p.stage_gate):
                    g.status = "passed"
                    g.requirements = [{**r, "done": True, "evidence": "Dev data"} for r in g.requirements]
                    g.save()
            made.append(p)
        late = made[1]  # Bengaluru: overdue work, a risk that occurred, a scope change waiting
        Task.objects.filter(project=late, kind="task", status="in_progress").update(due_on=today - timedelta(days=6))
        for p, (t, cat, pr, im, o) in zip(made[:8], [("Landlord delays handover", "schedule", 3, 4, "nikhil.jain@click.dev"),
                                                      ("Permit for dark store refused", "compliance", 4, 4, "nikhil.jain@click.dev"),
                                                      ("Hub lease costs rise", "budget", 3, 3, "nikhil.jain@click.dev"),
                                                      ("Partner adoption lower than planned", "scope", 3, 3, "kavya.reddy@click.dev"),
                                                      ("Payout provider API change", "technical", 2, 4, "kavya.reddy@click.dev"),
                                                      ("Drivers resist new routes", "resource", 3, 2, "rahul.verma@click.dev"),
                                                      ("Supplier can't meet spec", "quality", 2, 3, "rahul.verma@click.dev"),
                                                      ("Audit date brought forward", "schedule", 2, 5, "kavya.reddy@click.dev")]):
            ProjectRisk.objects.create(organization=org, project=p, number=n("prj_risk"), title=t, category=cat, probability=pr, impact=im, score=pr * im, owner=u(o),
                                       mitigation="Weekly review with the sponsor", escalated=pr * im >= 15)
        ProjectIssue.objects.create(organization=org, project=late, number=n("prj_issue"), title="Fit-out contractor two weeks late", severity="high",
                                    owner=u("nikhil.jain@click.dev"), status="action", action="Second contractor engaged for electrical work")
        ChangeRequest.objects.create(organization=org, project=late, number=n("prj_change"), title="Add cold-storage room", reason="Grocery range needs chilled stock",
                                     scope_impact="New cold room", schedule_impact_days=14, budget_impact=450000, requested_by=u("nikhil.jain@click.dev"), status="assessing")
        StatusReport.objects.create(organization=org, project=made[0], period_end=today - timedelta(days=today.weekday() + 1), overall="green", schedule="green", budget="green",
                                    this_period="Site handed over; hiring started.", next_period="Equipment install.", status="submitted", submitted_by=u("nikhil.jain@click.dev"),
                                    computed={"overall": "green"})
        Benefit.objects.create(organization=org, project=made[6], title="Packaging cost per order down", measurement="Cost per order", unit="INR", baseline=Decimal("6"), target=Decimal("4.5"),
                               actual=Decimal("4.8"), owner=u("priya.menon@click.dev"), status="partial", expected_on=today, realized_on=today)
        Lesson.objects.create(organization=org, project=made[11], title="Book contractors before the lease is signed", category="vendor",
                              problem="Refit slipped three weeks waiting for a contractor.", recommendation="Pre-qualify two contractors during site selection.",
                              owner=u("rahul.verma@click.dev"))
        for d in range(1, 6):
            day = today - timedelta(days=d)
            if day.weekday() < 5:
                t = made[3].tasks.filter(assignee=u("tara.singh@click.dev")).exclude(kind="phase").first() or made[3].tasks.exclude(kind="phase").first()
                Timesheet.objects.create(organization=org, user=u("tara.singh@click.dev"), project=made[3], task=t, worked_on=day, hours=6, description="Portal build",
                                         status="approved" if d > 2 else "submitted", decided_by=u("kavya.reddy@click.dev") if d > 2 else None)
        for p in made:
            if p.status in pc.ACTIVE:
                pp.health(p)

    def _legal(self, org, people):
        """DEVELOPMENT legal data: signatories, clauses and templates, 16 contracts across types and states (amendments,
        a renewal, an auto-renewing lease near its notice deadline), 20+ obligations, requests, 6 matters incl. a dispute and
        litigation, counsel and an engagement, a legal hold and IP. All marked [DEV DATA]; never production legal records."""
        from apps.legal import core as lc
        from apps.legal.models import (Clause, Communication, Contract, ContractType, ContractVersion, CounselFirm, Deadline, Engagement, LegalAsset, LegalEntity,
                                       LegalHold, LegalRequest, Matter, Obligation, Signatory, Template)
        from apps.relationships.models import ExternalOrganization

        if Contract.objects.filter(organization=org).exists():
            return
        u = people.get
        today = timezone.localdate()
        n = lambda key: lc.num(org, key)  # noqa: E731
        ent = LegalEntity.objects.get(organization=org, code="CLICK-IN")
        for who, limit, title in (("ananya.rao@click.dev", None, "Chief Executive Officer"), ("priya.menon@click.dev", Decimal("50000000"), "Head of Finance"),
                                  ("rehana.mirza@click.dev", Decimal("5000000"), "General Counsel")):
            Signatory.objects.get_or_create(organization=org, user=u(who), legal_entity=ent, defaults={"authority_limit": limit, "title": title,
                                                                                                        "effective_from": date(2026, 1, 1), "basis": "[DEV DATA] Board resolution BR-2026-01"})
        clauses = {}
        for title, cat, risk in (("Limitation of liability", "liability", "high"), ("Mutual confidentiality", "confidentiality", "low"),
                                 ("Data protection", "data_protection", "medium"), ("Termination for convenience", "termination", "medium"),
                                 ("Governing law — India", "governing_law", "low"), ("Payment terms — 30 days", "payment", "low"), ("IP ownership", "ip", "medium")):
            clauses[cat] = Clause.objects.create(organization=org, number=n("legal_clause"), title=title, category=cat, risk=risk, status="approved",
                                                 text=f"[DEV DATA] Standard {title.lower()} clause.", fallback_text=f"[DEV DATA] Fallback {title.lower()} position.",
                                                 author=u("aman.verma@click.dev"), approved_by=u("rehana.mirza@click.dev"))
        types = {t.code: t for t in ContractType.objects.filter(organization=org)}
        for code in ("NDA", "SUPPLIER", "PARTNER", "DPA"):
            t = Template.objects.create(organization=org, number=n("legal_template"), name=f"{types[code].name} — standard", contract_type=types[code], status="approved",
                                        body=f"[DEV DATA] {types[code].name} between {{click_entity}} and {{counterparty}} …", author=u("aman.verma@click.dev"),
                                        approved_by=u("rehana.mirza@click.dev"))
            t.clauses.set([clauses["confidentiality"], clauses["governing_law"]])
        parties = list(ExternalOrganization.objects.filter(organization=org).order_by("legal_name")[:10])
        party = lambda i: {"counterparty": parties[i % len(parties)]} if parties else {"counterparty_name": f"[DEV] Counterparty {i}"}  # noqa: E731
        specs = [  # title, type, status, start offset, months, value, renewal, notice, risk, data, classification, owner
            ("Cloud hosting SaaS", "SAAS", "active", -300, 12, 4800000, "automatic", 60, "medium", True, "internal", "vikram.shah@click.dev"),
            ("Hyderabad hub lease", "LEASE", "active", -700, 36, 21600000, "automatic", 90, "high", False, "confidential", "farhan.ali@click.dev"),
            ("Packaging supply", "SUPPLIER", "active", -200, 24, 3600000, "manual", 30, "low", False, "internal", "tanvi.joshi@click.dev"),
            ("Restaurant partner standard terms", "PARTNER", "active", -400, 24, None, "manual", 30, "low", True, "internal", "meera.nair@click.dev"),
            ("Delivery fleet services MSA", "MSA", "active", -150, 36, 12000000, "manual", 60, "medium", True, "internal", "rahul.verma@click.dev"),
            ("Fleet services SOW 2", "SOW", "active", -60, 6, 1800000, "none", 15, "low", False, "internal", "rahul.verma@click.dev"),
            ("Payments gateway DPA", "DPA", "active", -320, 24, None, "manual", 30, "medium", True, "confidential", "priya.menon@click.dev"),
            ("Mutual NDA — acquisition target", "NDA", "active", -20, 24, None, "none", 0, "low", False, "privileged", "ananya.rao@click.dev"),
            ("Enterprise customer — TechPark", "CUSTOMER", "negotiation", 20, 12, 2400000, "manual", 30, "medium", True, "internal", "aditya.sen@click.dev"),
            ("Marketing agency retainer", "SERVICE", "pending_approval", 10, 12, 1500000, "manual", 30, "low", False, "internal", "nandini.iyer@click.dev"),
            ("Warehouse racking supply", "SUPPLIER", "draft", 30, 12, 900000, "none", 30, "low", False, "internal", "tanvi.joshi@click.dev"),
            ("Legacy courier agreement", "SERVICE", "expired", -800, 24, 1200000, "manual", 30, "low", False, "internal", "rahul.verma@click.dev"),
            ("Old POS licence", "SAAS", "terminated", -500, 24, 600000, "automatic", 30, "low", False, "internal", "vikram.shah@click.dev"),
            ("HR systems licence", "SAAS", "expiring", -340, 12, 1100000, "manual", 30, "low", True, "internal", "sneha.iyer@click.dev"),
            ("Pharmacy partner agreement", "PARTNER", "review", 5, 24, None, "manual", 30, "medium", True, "internal", "meera.nair@click.dev"),
        ]
        made = []
        lawyer = lambda cls: u("rehana.mirza@click.dev" if cls == "privileged" else "aman.verma@click.dev")  # noqa: E731  privileged → General Counsel only
        for i, (title, code, status, off, months, value, ren, notice, risk, data, cls, owner) in enumerate(specs):
            start = today + timedelta(days=off)
            c = Contract.objects.create(
                organization=org, number=n("legal_contract"), title=title, contract_type=types[code], legal_entity=ent, **party(i), owner=u(owner),
                business_owner=u(owner), legal_owner=lawyer(cls), requested_by=u(owner), drafter=lawyer(cls),
                purpose=f"[DEV DATA] {title}", starts_on=start, effective_on=start, ends_on=lc._add_months(start, months) - timedelta(days=1),
                signed_on=start - timedelta(days=5) if status in ("active", "expiring", "expired", "terminated") else None, renewal_type=ren, notice_days=notice,
                value=Decimal(value) if value else None, currency="INR", risk_level=risk, risk_confirmed_by=u("aman.verma@click.dev") if risk != "low" else None,
                data_processing=data, classification=cls, status=status, governing_law="India", jurisdiction="Hyderabad courts",
                liability_cap="12 months' fees" if value else "", termination={"type": "convenience", "reason": "[DEV DATA] Replaced", "status": "approved"}
                if status == "terminated" else {})
            body = f"[DEV DATA] {title} — agreed terms."
            ContractVersion.objects.create(contract=c, version=1, kind="draft", body=body, sha256=lc.sha(body), author=u("aman.verma@click.dev"))
            if status in ("active", "expiring", "expired", "terminated"):
                fv = ContractVersion.objects.create(contract=c, version=2, kind="final", body=body, sha256=lc.sha(body), author=u("aman.verma@click.dev"))
                ex = ContractVersion.objects.create(contract=c, version=3, kind="executed", body=body, sha256=fv.sha256, author=u("aman.verma@click.dev"),
                                                    summary="Executed copy (dev data)")
                c.executed_version = ex
                c.signatures = [{"party": "click", "name": "Ananya Rao", "at": f"{c.signed_on}T10:00:00", "method": "e-signature", "reference": f"DEV-SIG-{i}",
                                 "version": 2, "sha256": fv.sha256}, {"party": "counterparty", "name": "[DEV] Authorised signatory", "at": f"{c.signed_on}T12:00:00",
                                                                     "method": "e-signature", "reference": f"DEV-SIG-{i}-B", "version": 2, "sha256": fv.sha256}]
                c.save()
            lc.assess(c)
            made.append(c)
        msa = made[4]
        made[5].parent, made[5].relation = msa, "addendum"
        made[5].save()
        amend = Contract.objects.create(organization=org, number=n("legal_contract"), title="Amendment 1 — fleet rates", contract_type=types["MSA"], relation="amendment",
                                        parent=msa, legal_entity=ent, counterparty=msa.counterparty, counterparty_name=msa.counterparty_name, owner=msa.owner,
                                        business_owner=msa.business_owner, legal_owner=msa.legal_owner, requested_by=msa.owner, status="draft", value=Decimal("1500000"),
                                        purpose="[DEV DATA] Fuel surcharge revision")
        ContractVersion.objects.create(contract=amend, version=1, kind="redline", body="[DEV DATA] Rate card revised", sha256=lc.sha("[DEV DATA] Rate card revised"),
                                       author=u("aman.verma@click.dev"))
        ren = Contract.objects.create(organization=org, number=n("legal_contract"), title="Courier agreement — renewal", contract_type=types["SERVICE"], relation="renewal",
                                      parent=made[11], legal_entity=ent, counterparty=made[11].counterparty, counterparty_name=made[11].counterparty_name,
                                      owner=made[11].owner, business_owner=made[11].business_owner, legal_owner=made[11].legal_owner, status="review",
                                      value=Decimal("1300000"), purpose="[DEV DATA] Renewal on revised terms")
        for c in (amend, ren):
            lc.assess(c)
        lease = made[1]  # auto-renewing lease reaching its notice deadline: make the end date 120 days away
        lease.ends_on = today + timedelta(days=lease.notice_days + 30)
        lease.status = "expiring"
        lease.save(update_fields=["ends_on", "status"])
        ob_specs = [("Monthly uptime report", "reporting", "monthly", 0), ("Insurance certificate renewal", "insurance", "annual", 1),
                    ("Quarterly quality audit", "audit", "quarterly", 2), ("Monthly settlement statement", "payment", "monthly", 3),
                    ("SLA review", "sla", "quarterly", 4), ("Fleet safety certification", "certification", "annual", 4),
                    ("Annual security review", "security_review", "annual", 6), ("Delete data on exit", "data_deletion", "once", 6),
                    ("Rent escalation notice", "notice", "annual", 1), ("Maintenance schedule", "maintenance", "quarterly", 1),
                    ("Partner compliance submission", "compliance_submission", "annual", 3), ("Return confidential information", "data_retention", "once", 7),
                    ("Licence true-up", "payment", "annual", 13), ("SOW deliverable acceptance", "delivery", "once", 5)]
        k = 0
        for title, kind, freq, idx in ob_specs:
            c = made[idx]
            for j, due in enumerate((today - timedelta(days=12 - k % 5), today + timedelta(days=10 + k * 3))):
                status = ("overdue" if j == 0 and k % 3 == 0 else "completed" if j == 0 else "upcoming")
                Obligation.objects.create(organization=org, contract=c, number=n("legal_obligation"), title=title, kind=kind, frequency=freq, due_on=due,
                                          owner=c.owner, reviewer=u("aman.verma@click.dev"), risk="high" if kind in ("insurance", "data_deletion", "security_review") else "medium",
                                          status=status, evidence=[{"kind": "report", "reference": f"DEV-EV-{k}", "by": "dev", "at": str(today)}] if status == "completed" else [],
                                          completed_by=u("aman.verma@click.dev") if status == "completed" else None,
                                          completed_at=timezone.now() if status == "completed" else None, survives_termination=kind == "data_deletion")
                k += 1
        for kind, title, who, status in (("nda", "NDA for logistics pilot", "rahul.verma@click.dev", "new"), ("legal_advice", "Can we use partner logos in ads?", "nandini.iyer@click.dev", "assigned"),
                                         ("contract", "Supplier agreement for cold-chain boxes", "tanvi.joshi@click.dev", "in_review"),
                                         ("privacy", "Customer data sharing with insurer", "zoya.ahmed@click.dev", "waiting_info"),
                                         ("employment", "Non-compete clause question", "sneha.iyer@click.dev", "resolved")):
            LegalRequest.objects.create(organization=org, number=n("legal_request"), kind=kind, title=title, description=f"[DEV DATA] {title}", requester=u(who),
                                        status=status, assignee=u("aman.verma@click.dev") if status != "new" else None, needed_by=today + timedelta(days=14),
                                        resolution="Answered in writing." if status == "resolved" else "")
        law = parties[-1] if parties else None
        firm = CounselFirm.objects.create(organization=org, external=law, specialization=["Commercial litigation", "Arbitration"], jurisdictions=["Telangana", "Delhi"],
                                          lawyers=["[DEV] Senior partner — lead"], rate_terms="[DEV DATA] Blended hourly", rating=4) if law else None
        matters = []
        for title, kind, risk, cls, status, forum in (("Unpaid invoices — courier dispute", "dispute", "medium", "confidential", "strategy", ""),
                                                      ("Consumer complaint — district commission", "litigation", "high", "confidential", "action", "District Consumer Commission, Hyderabad"),
                                                      ("Trademark opposition — CLICK mark", "ip", "medium", "internal", "investigation", "Trade Marks Registry"),
                                                      ("Data protection readiness advice", "data_privacy", "medium", "privileged", "assigned", ""),
                                                      ("Partner termination claim", "claim", "high", "privileged", "triage", "Arbitration (seat: Hyderabad)"),
                                                      ("Shop & establishment registration query", "regulatory", "low", "internal", "closed", "Labour Department")):
            m = Matter.objects.create(organization=org, number=n("legal_matter"), title=title, kind=kind, risk=risk, classification=cls, status=status, forum=forum,
                                      description=f"[DEV DATA] {title}", owner=u("aman.verma@click.dev"), business_owner=u("rahul.verma@click.dev"),
                                      counsel=firm if kind in ("dispute", "litigation", "claim") else None, contract=made[11] if kind == "dispute" else None,
                                      amount_reference=Decimal("450000") if kind in ("dispute", "claim") else None, outcome="Registered" if status == "closed" else "",
                                      closed_on=today - timedelta(days=10) if status == "closed" else None)
            m.team.set([u("aman.verma@click.dev"), u("rehana.mirza@click.dev")])
            matters.append(m)
        lit = matters[1]
        for title, kind, d in (("Written statement", "filing", 9), ("Hearing", "hearing", 21), ("Reply to notice", "response", -2)):
            Deadline.objects.create(organization=org, matter=lit, kind=kind, title=title, due_on=today + timedelta(days=d), owner=u("aman.verma@click.dev"),
                                    authority=lit.forum)
        Deadline.objects.create(organization=org, contract=lease, kind="notice", title="Lease renewal notice", due_on=lc.notice_deadline(lease), owner=lease.owner)
        Communication.objects.create(organization=org, matter=matters[0], direction="in", kind="notice", party=made[11].party or "Courier", subject="Demand notice",
                                     on=today - timedelta(days=20), summary="[DEV DATA] Demand for unpaid invoices", document_reference="DEV-DOC-77")
        if firm:
            Engagement.objects.create(organization=org, number=n("legal_engagement"), firm=firm, matter=lit, title="Defend consumer complaint", scope="[DEV DATA] Representation",
                                      fee_arrangement="capped", budget_reference=Decimal("300000"), conflict_check="cleared",
                                      conflict_note="[DEV DATA] Firm confirmed no conflict by email", status="active", starts_on=today - timedelta(days=30),
                                      requested_by=u("aman.verma@click.dev"))
        h = LegalHold.objects.create(organization=org, number=n("legal_hold"), matter=matters[4], title="Preserve partner termination records", scope="Partner file and emails",
                                     records=[{"type": "legal.contract", "id": str(made[14].pk)}], starts_on=today - timedelta(days=5), status="active",
                                     instructions="[DEV DATA] Do not delete or edit partner records.")
        h.custodians.set([u("meera.nair@click.dev")])
        for kind, title, reg, ren in (("trademark", "CLICK (word mark)", "TM-DEV-001", 400), ("domain", "click.dev", "", 60), ("business_license", "Trade licence — Hyderabad", "TL-DEV-9", 45),
                                      ("copyright", "Click app UI", "", None)):
            LegalAsset.objects.create(organization=org, number=n("legal_asset"), kind=kind, title=title, owner_entity=ent, responsible=u("aman.verma@click.dev"),
                                      jurisdiction="India", registration_number=reg, renewal_on=today + timedelta(days=ren) if ren else None, status="registered")

    def _marketing(self, org, people):
        """DEVELOPMENT marketing: a programme, an audience on the CRM 'High-value' segment, a draft retention campaign and
        a creative in review. No sends are made by the seed."""
        from apps.crm.models import Segment
        from apps.marketing import core
        from apps.marketing.models import Audience, Campaign, Content, Program

        if Campaign.objects.filter(organization=org).exists():
            return
        arun, sara = people["arun.pillai@click.dev"], people["sara.khan@click.dev"]
        today = timezone.localdate()
        prog = Program.objects.create(organization=org, number=core.num(org, "mkt_program"), kind="program", name="Festival growth programme",
                                      objective="Grow repeat orders through the festival season", starts_on=today, ends_on=today + timedelta(days=60),
                                      budget=Decimal("500000"), owner=people["nandini.iyer@click.dev"], status="approved")
        seg = Segment.objects.filter(organization=org, code="HIGH-VALUE").first()
        aud = Audience.objects.create(organization=org, number=core.num(org, "mkt_audience"), name="High-value, not contacted recently", segment=seg,
                                      suppressions=["internal", "contacted_recently", "active_complaint"], owner=arun)
        content = Content.objects.create(organization=org, kind="push", title="Your festive favourites are back", body="Order again and get free delivery this week.",
                                         owner=sara, status="internal_review", channel="push", publish_on=timezone.now() + timedelta(days=2))
        Campaign.objects.create(organization=org, number=core.num(org, "mkt_campaign"), name="Festive repeat-order push", kind="retention",
                                objective="Bring high-value customers back for a festive order", program=prog, audience=aud, channels=["in_app", "push"],
                                budget=Decimal("50000"), click_contribution=Decimal("50000"), starts_at=timezone.now() + timedelta(days=2),
                                ends_at=timezone.now() + timedelta(days=16), content=content,
                                brief={"key_message": "Festive favourites, free delivery", "cta": "Order now", "business_problem": "Repeat orders dip after Diwali"},
                                message={"title": "Your festive favourites are back", "body": "Order again this week — free delivery.", "link_path": "/"},
                                owner=arun, status="planning")

    def _operations(self, org, people):
        """DEVELOPMENT operations: open work, a field assignment, an incident, an exception and capacity for the next days."""
        from apps.locations.models import Location
        from apps.operations import core
        from apps.operations.models import CapacitySlot, ChecklistTemplate, Incident, WorkItem

        if WorkItem.objects.filter(organization=org).exists():
            return
        sunita, vijay = people["sunita.rao@click.dev"], people["vijay.kumar@click.dev"]
        hub = Location.objects.filter(organization=org, name="Gachibowli Delivery Hub").first()
        store = Location.objects.filter(organization=org, name="Click Store Banjara Hills").first()
        if hub is None or store is None:
            return
        now = timezone.now()
        opening = ChecklistTemplate.objects.get(organization=org, code="OPENING")
        field = ChecklistTemplate.objects.get(organization=org, code="FIELD")
        rows = [("Morning opening — Banjara Hills store", "task", "branch", store, "high", opening, sunita, now + timedelta(hours=2)),
                ("Replace pickup-counter scanner", "work_order", "maintenance", store, "medium", None, sunita, now + timedelta(days=1)),
                ("Verify new partner kitchen setup", "field", "partner", hub, "medium", field, vijay, now + timedelta(hours=6)),
                ("Evening dispatch wave", "service", "delivery", hub, "critical", None, vijay, now + timedelta(hours=8))]
        for title, kind, op, loc, prio, tpl, who, due in rows:
            checklist = [{**i, "status": "pending", "note": "", "by": None, "at": None} for i in tpl.items] if tpl else []
            WorkItem.objects.create(organization=org, number=core.num(org, "ops_work"), kind=kind, operation_type=op, title=title, location=loc, org_unit=loc.org_unit,
                                    priority=prio, status="assigned", owner=sunita, assignee=who, resource_type="employee", due_at=due, checklist=checklist,
                                    planned_start=now + timedelta(hours=1), planned_end=due, instructions="Development seed data", created_by=sunita)
        Incident.objects.create(organization=org, number=core.num(org, "ops_incident"), title="Cold-chain fridge failure at hub", category="equipment", severity="high",
                                status="investigating", location=hub, org_unit=hub.org_unit, owner=sunita, detected_at=now - timedelta(hours=3), reported_by=vijay,
                                impact="Chilled orders moved to the store fridge", timeline=[{"at": (now - timedelta(hours=3)).isoformat(), "by": str(vijay), "entry": "Logged"}])
        core.raise_exception(None, org, "missing_resource", "Evening wave short of two riders", priority="medium", owner=sunita, location=hub)
        for i in range(4):
            CapacitySlot.objects.create(organization=org, location=hub, service="delivery", date=timezone.localdate() + timedelta(days=i), unit="orders",
                                        available=400, reserved=120 + i * 60, used=0, expected_demand=380 + i * 40, source="dev_seed")

    def _locations(self, org, people):
        """DEVELOPMENT places: existing warehouses and branch units linked to the place master, plus HQ, a retail branch, a
        pickup point, a hub, a service center and a partner-operated location in different statuses. Development data only."""
        from apps.locations import core
        from apps.locations.models import Branch, GeoArea, Location, LocationService, LocationType, ManagerAssignment, Schedule

        if Location.objects.filter(organization=org, source="dev_seed").exists():
            return
        ritu = people["ritu.sharma@click.dev"]
        india, _ = GeoArea.objects.get_or_create(organization=org, code="IN", defaults={"level": "country", "name": "India", "timezone": "Asia/Kolkata"})
        tg, _ = GeoArea.objects.get_or_create(organization=org, code="IN-TG", defaults={"level": "state", "name": "Telangana", "parent": india})
        dl, _ = GeoArea.objects.get_or_create(organization=org, code="IN-DL", defaults={"level": "state", "name": "Delhi", "parent": india})
        hyd, _ = GeoArea.objects.get_or_create(organization=org, code="IN-TG-HYD", defaults={"level": "city", "name": "Hyderabad", "parent": tg, "postal_prefixes": ["500"]})
        ndl, _ = GeoArea.objects.get_or_create(organization=org, code="IN-DL-NDL", defaults={"level": "city", "name": "New Delhi", "parent": dl, "postal_prefixes": ["110"]})
        core.link_existing(org)
        t = {x.key: x for x in LocationType.objects.filter(organization=org)}
        hyd_unit = OrgUnit.objects.get(organization=org, code="HYD-BR")
        week = {d: [["09:00", "21:00"]] for d in ("mon", "tue", "wed", "thu", "fri", "sat")} | {"sun": [["10:00", "18:00"]]}
        specs = [  # name, type, city, area, pin, lat, lng, ownership, status
            ("Click Headquarters", "headquarters", hyd, "Hitec City", "500081", "17.4483", "78.3915", "click_leased", "active"),
            ("Click Store Banjara Hills", "click_store", hyd, "Banjara Hills", "500034", "17.4156", "78.4347", "click_leased", "active"),
            ("Madhapur Pickup Point", "pickup_point", hyd, "Madhapur", "500081", "17.4401", "78.3489", "click_operated", "active"),
            ("Gachibowli Delivery Hub", "hub", hyd, "Gachibowli", "500032", "17.4401", "78.3489", "click_operated", "active"),
            ("Kukatpally Service Center", "service_center", hyd, "Kukatpally", "500072", "17.4849", "78.4138", "click_leased", "planned"),
            ("Spice Route Kitchen (partner)", "partner_restaurant", hyd, "Jubilee Hills", "500033", "17.4326", "78.4071", "partner_operated", "active"),
            ("Connaught Place Pop-up", "temporary_site", ndl, "Connaught Place", "110001", "28.6315", "77.2167", "temporary", "active"),
        ]
        made = {}
        from apps.partners.models import Partner

        partner = Partner.objects.filter(status="active").first()
        for name, tkey, area, locality, pin, lat, lng, own, st in specs:
            if own.startswith("partner") and partner is None:
                continue
            loc = Location.objects.create(organization=org, code=core.next_code(org, "location", area.name), name=name, location_type=t[tkey], geo_area=area,
                                          city=area.name, state=area.parent.name, area=locality, postal_code=pin, latitude=lat, longitude=lng, ownership=own,
                                          operator_partner=partner if own.startswith("partner") else None, status=st, org_unit=hyd_unit if area == hyd else None,
                                          address_line1=f"{locality} main road", capabilities=t[tkey].default_capabilities, source="dev_seed", owner=ritu, created_by=ritu,
                                          approved_by=people["farhan.ali@click.dev"], effective_from=timezone.localdate(), is_temporary=own == "temporary",
                                          temporary_until=timezone.localdate() + timedelta(days=30) if own == "temporary" else None,
                                          notes="Development seed data")
            if st == "active":
                Schedule.objects.create(organization=org, location=loc, purpose="general", weekly=week)
            made[tkey] = loc
        for key, svc in (("click_store", "retail"), ("click_store", "returns"), ("pickup_point", "parcel_pickup"), ("pickup_point", "food_pickup"),
                         ("hub", "delivery"), ("partner_restaurant", "food_prep")):
            if key in made:
                LocationService.objects.create(organization=org, location=made[key], service=svc, is_active=True, starts_on=timezone.localdate(),
                                               service_area={"cities": [made[key].city]})
        arjun = people["arjun.kumar@click.dev"]
        branches = [("Banjara Hills Store", "click_store", "retail", "active"), ("Madhapur Pickup", "pickup_point", "pickup", "temporarily_closed"),
                    ("Kukatpally Service Branch", "service_center", "service", "under_setup"), ("CP Festival Pop-up", "temporary_site", "popup", "active")]
        for name, key, btype, st in branches:
            if key not in made:
                continue
            b = Branch.objects.create(organization=org, code=core.next_code(org, "branch", made[key].city), name=name, location=made[key], branch_type=btype, status=st,
                                      customer_status="open" if st == "active" else "closed", operational_status="operating" if st == "active" else "down",
                                      lifecycle_stage="active" if st == "active" else "setup", is_temporary=btype == "popup",
                                      temporary_until=made[key].temporary_until, opened_at=timezone.now() if st == "active" else None,
                                      temp_closed_on=timezone.localdate() if st == "temporarily_closed" else None,
                                      reopen_planned_on=timezone.localdate() + timedelta(days=7) if st == "temporarily_closed" else None,
                                      status_reason="Renovation of the pickup counter" if st == "temporarily_closed" else "", created_by=ritu,
                                      proposal={"justification": "Development seed data"})
            ManagerAssignment.objects.create(organization=org, branch=b, user=arjun, role="branch_manager", kind="primary", starts_on=timezone.localdate(),
                                             reason="Development seed")
            if st == "under_setup":
                core.ensure_checklist(b, "readiness")

    def _sales(self, org, people):
        """DEVELOPMENT sales data: a business account (on the shared organization master), leads and an opportunity in
        proposal. Clearly development data."""
        from apps.relationships.models import ExternalOrganization
        from apps.sales import core
        from apps.sales.models import Account, Lead, Opportunity, PipelineStage, StageChange, Territory

        varun, maya = people["varun.nair@click.dev"], people["maya.krishnan@click.dev"]
        hyd = OrgUnit.objects.get(organization=org, code="HYD-BR")
        terr, _ = Territory.objects.get_or_create(organization=org, code="HYD", defaults={"name": "Hyderabad", "cities": ["Hyderabad"], "states": ["Telangana"],
                                                                                         "org_unit": hyd, "owner": maya})
        ext = ExternalOrganization.objects.filter(organization=org, legal_name="Sunrise Hospitality Pvt Ltd").first()
        if ext is None:
            ext = ExternalOrganization.objects.create(organization=org, code=core.num(org, "ext_org"), legal_name="Sunrise Hospitality Pvt Ltd", org_type="company",
                                                      industry="Hotels", city="Hyderabad", state="Telangana", email="purchase@sunrise.example", owner=varun,
                                                      created_by=varun, address="Banjara Hills, Hyderabad")
        acc = Account.objects.filter(external=ext).first() or Account.objects.create(
            organization=org, number=core.num(org, "sales_account"), external=ext, segment="mid", owner=varun, org_unit=hyd, territory=terr,
            credit_limit=Decimal("500000"), payment_terms_days=30, billing_address=ext.address)
        if not Lead.objects.filter(organization=org).exists():
            for name, company, src, val in [("Rekha Menon", "Lotus Cafe Chain", "website", "250000"), ("Amit Bose", "", "customer_app", "0"),
                                            ("Salim Ali", "Metro Clinics", "partner_referral", "800000")]:
                lead = Lead(organization=org, number=core.num(org, "lead"), name=name, company=company, source=src, expected_value=Decimal(val),
                            lead_type="b2c" if not company else "b2b", owner=varun, org_unit=hyd, territory=terr, created_by=varun,
                            consent_to_contact=True, email=f"{name.split()[0].lower()}@example.com", interest="Office pantry supplies")
                lead.score, lead.score_reasons = core.score_lead(lead)
                lead.save()
        if not Opportunity.objects.filter(organization=org).exists():
            st = PipelineStage.objects.get(organization=org, key="proposal")
            opp = Opportunity.objects.create(organization=org, number=core.num(org, "opportunity"), name="Sunrise — housekeeping & pantry supplies",
                                             account=acc, stage=st, probability=st.probability, amount=Decimal("180000"), owner=varun, org_unit=hyd, territory=terr,
                                             expected_close=timezone.localdate() + timedelta(days=20), commercial_model="click_owned_inventory",
                                             stage_changed_at=timezone.now(), next_action="Send revised quote")
            StageChange.objects.create(opportunity=opp, to_stage="proposal", amount=opp.amount, actor=varun, note="Development seed")

    def _crm(self, org, people):
        """DEVELOPMENT CRM data: two dynamic segments and health for customers who have orders (computed, not invented)."""
        from apps.crm import core
        from apps.crm.models import Segment

        rhea = people["rhea.das@click.dev"]
        for code, name, rules, purpose in [("HIGH-VALUE", "High-value customers", [{"field": "lifetime_value", "op": "gte", "value": 5000}], "Account care"),
                                           ("LAPSED", "Lapsed 45+ days", [{"field": "days_since_last_order", "op": "gte", "value": 45},
                                                                         {"field": "orders_count", "op": "gte", "value": 1}], "Win-back (needs consent for marketing)")]:
            seg, _ = Segment.objects.get_or_create(organization=org, code=code, defaults={"name": name, "kind": "dynamic", "rules": rules, "purpose": purpose, "owner": rhea})
            core.refresh_segment(org, seg)
        core.recompute(org, limit=500)

    def _relationships(self, org, people):
        """DEVELOPMENT relationships: existing suppliers / partners / carriers under the organization master, one partner
        application in onboarding, and a supplier portal account (external) linked to Kalpana Office Supplies."""
        from apps.relationships import core
        from apps.relationships.models import ExternalOrganization, ExternalUser, OnboardingCase, OnboardingTemplate, Relationship

        core.link_existing(org)
        meera = people["meera.nair@click.dev"]
        if not ExternalOrganization.objects.filter(organization=org, legal_name="GreenLeaf Organics LLP").exists():
            o = ExternalOrganization.objects.create(organization=org, code=core.num(org, "ext_org"), legal_name="GreenLeaf Organics LLP", trading_name="GreenLeaf",
                                                    org_type="llp", industry="Food & grocery", city="Hyderabad", state="Telangana", email="hello@greenleaf.example",
                                                    owner=meera, created_by=meera)
            r = Relationship.objects.create(organization=org, number=core.num(org, "relationship"), external=o, kind="merchant_partner", category="Organic food",
                                            status="onboarding", stage="verification", owner=meera, commercial_model="marketplace", territory=["Hyderabad"])
            tpl = OnboardingTemplate.objects.get(organization=org, code="partner")
            items = [{**i, "status": "done" if i["section"] == "Business" else "pending"} for i in tpl.items]
            OnboardingCase.objects.create(organization=org, number=core.num(org, "onboarding"), relationship=r, template=tpl, items=items,
                                          started_by=people["omar.siddiqui@click.dev"])
        kal = Relationship.objects.filter(organization=org, supplier__legal_name__startswith="Kalpana").first()
        if kal:
            user = User.objects.filter(email__iexact="orders@kalpana.example").first() or User.objects.create_user("orders@kalpana.example", DEV_PASSWORD,
                                                                                                                full_name="Kalpana order desk")
            acct, _ = OSAccount.objects.get_or_create(user=user, defaults={"organization": org, "kind": AccountKind.EXTERNAL, "status": OSAccount.Status.ACTIVE,
                                                                          "onboarding_completed_at": timezone.now()})
            acct.preferences = {**(acct.preferences or {}), "dev_persona": "Supplier portal (Kalpana)"}
            acct.save()
            RoleAssignment.objects.get_or_create(user=user, role=Role.objects.get(organization=org, key="supplier-portal-user"), is_active=True,
                                                 defaults={"note": "Development seed"})
            ExternalUser.objects.get_or_create(relationship=kal, user=user, defaults={"external": kal.external, "role": "sales"})

    def _supply_chain(self, org, people):
        """DEVELOPMENT logistics: Click's own fleet and a partner rider network (no external carrier is pretended),
        a vehicle, rate cards, and inbound shipments for open purchase orders."""
        from apps.inventory.models import Warehouse
        from apps.supplychain import network, shipments
        from apps.supplychain.models import Carrier, RateCard, Vehicle

        if Carrier.objects.filter(organization=org).exists():
            return
        today = timezone.localdate()
        fleet = Carrier.objects.create(organization=org, code="CAR-FLEET", name="Click Fleet", kind="own_fleet", status="active", modes=["van", "bike"],
                                       service_areas=["Hyderabad"], contact_name="Manoj Yadav", daily_capacity=120)
        riders = Carrier.objects.create(organization=org, code="CAR-RIDERS", name="Click partner riders", kind="partner_network", status="active",
                                        modes=["bike"], service_areas=["Hyderabad", "New Delhi"], daily_capacity=400)
        for c, base, km, pkg in ((fleet, "60", "8", "5"), (riders, "35", "6", "0")):
            RateCard.objects.create(carrier=c, name="Standard city", base=Decimal(base), per_km=Decimal(km), per_package=Decimal(pkg), minimum=Decimal("40"),
                                    fuel_surcharge_pct=Decimal("0"), valid_from=today - timedelta(days=30))
        Vehicle.objects.create(organization=org, registration="TS09EX4521", kind="van", capacity_kg=Decimal("800"), capacity_packages=80, owner_kind="click",
                               carrier=fleet, insurance_expiry=today + timedelta(days=200))
        for w in Warehouse.objects.filter(organization=org):
            network.warehouse_node(w)
        shipments.sync(org)
        hyd = Warehouse.objects.filter(organization=org, code="HYD-CWH").first()
        if hyd:  # one sample delivery on Click's own fleet, planned for this afternoon (development data)
            src = network.warehouse_node(hyd)
            from apps.supplychain.models import ServiceLevel

            shipments._new(org, direction="outbound", source=src, destination_text="Click Hitech City office, Hyderabad", reference=("dev.seed", "sample-1", "Sample delivery"),
                           goods_owner=("click", "Click"), operator="click", carrier=fleet, lines=[("Corrugated shipping boxes", Decimal("20"), None, "")],
                           service_level=ServiceLevel.objects.filter(organization=org, code="SAME_DAY").first(), user=people["kiran.rao@click.dev"],
                           package_count=2, mode="van")

    def _inventory(self, org, people, units):
        """DEVELOPMENT inventory: two warehouses with bins, three SKUs (plain, batch + expiry / FEFO, serial), reorder rules,
        opening stock (dev shortcut — production opening balances go through approval) and a consignment owner."""
        from apps.inventory import stock
        from apps.inventory.models import InventoryItem, Location, StockOwner, StockPolicy, UnitOfMeasure, Warehouse, WarehouseType
        from apps.procurement.models import ProcurementCategory, Supplier

        if Warehouse.objects.filter(organization=org).exists():
            return
        rf = RequestFactory().post("/")
        rf.user = people["rahul.verma@click.dev"]
        from apps.access.authz import load_context
        from apps.inventory import setup as inv

        ctx = load_context(people["rahul.verma@click.dev"])
        wt = {t.code: t for t in WarehouseType.objects.filter(organization=org)}
        hyd = inv.create_warehouse(rf, ctx, {"code": "HYD-CWH", "name": "Hyderabad Central Warehouse", "type_id": wt["central"].pk, "org_unit_id": units["HYD-BR"].pk,
                                             "city": "Hyderabad", "state": "Telangana", "manager_id": people["manoj.yadav@click.dev"].pk, "capacity_units": 20000,
                                             "operating_hours": "Mon–Sat 7:00–22:00"})
        dl = inv.create_warehouse(rf, ctx, {"code": "DEL-DS1", "name": "Delhi Dark Store 1", "type_id": wt["dark_store"].pk, "org_unit_id": units["DEL-BR"].pk,
                                            "city": "New Delhi", "state": "Delhi", "capacity_units": 4000})
        for w in (hyd, dl):
            zone = Location.objects.create(warehouse=w, kind="zone", code="A", name="Ambient zone")
            for n in range(1, 5):
                Location.objects.create(warehouse=w, parent=zone, kind="bin", code=f"A-01-0{n}", barcode=f"{w.code}-A-01-0{n}", temperature="ambient")
            Location.objects.create(warehouse=w, kind="bin", code="C-01-01", barcode=f"{w.code}-C-01-01", temperature="chilled")
        pol = stock.policy(org)
        pol.default_receiving_warehouse = hyd
        pol.save(update_fields=["default_receiving_warehouse"])
        u = {x.code: x for x in UnitOfMeasure.objects.filter(organization=org)}
        cat = ProcurementCategory.objects.filter(organization=org, code="OPS-INV").first()
        box = InventoryItem.objects.create(organization=org, sku="PKG-BOX-M", name="Corrugated shipping box (medium)", item_type="packaging", category="Packaging",
                                           uom=u["EA"], barcode="8900000000011", avg_cost=Decimal("18.50"), procurement_category=cat)
        rice = InventoryItem.objects.create(organization=org, sku="ORG-RICE-5KG", name="Organic sona masoori rice 5 kg", item_type="produce", category="Organic",
                                            uom=u["EA"], barcode="8900000000028", track_batch=True, track_expiry=True, shelf_life_days=270,
                                            avg_cost=Decimal("410.00"), procurement_category=cat)
        scan = InventoryItem.objects.create(organization=org, sku="EQP-SCAN-ZB", name="Handheld barcode scanner", item_type="equipment", category="Equipment",
                                            uom=u["EA"], track_serial=True, avg_cost=Decimal("8200.00"), procurement_category=cat)
        StockPolicy.objects.create(item=box, warehouse=hyd, min_qty=200, max_qty=1500, reorder_point=400, safety_stock=150, lead_time_days=5)
        StockPolicy.objects.create(item=rice, warehouse=hyd, min_qty=40, max_qty=300, reorder_point=80, safety_stock=30, lead_time_days=7)
        StockPolicy.objects.create(item=rice, warehouse=dl, min_qty=20, max_qty=120, reorder_point=40, safety_stock=15, lead_time_days=7)
        click = stock.click_owner(org)
        bins = {w.code: {loc.code: loc for loc in w.locations.all()} for w in (hyd, dl)}
        today = timezone.localdate()
        seed = [(box, hyd, "A-01-01", 350, "", None, [], "18.50"), (rice, hyd, "A-01-02", 60, "RICE-B1", today + timedelta(days=12), [], "400.00"),
                (rice, hyd, "A-01-03", 90, "RICE-B2", today + timedelta(days=200), [], "415.00"), (rice, dl, "A-01-01", 25, "RICE-B2", None, [], "415.00"),
                (scan, hyd, "A-01-04", 3, "", None, ["ZB100-0001", "ZB100-0002", "ZB100-0003"], "8200.00")]
        for item, w, code, q, batch, exp, serials, cost in seed:
            stock.move(org, kind="opening", item=item, quantity=q, owner=click, to_location=bins[w.code][code], batch_no=batch, expiry_date=exp, serials=serials,
                       unit_cost=cost, reason_code="opening_balance", note="Development seed", reference=("inventory.opening", "dev-seed", "Dev opening"),
                       idempotency_key=f"dev-open-{item.sku}-{w.code}-{code}")
        kal = Supplier.objects.filter(organization=org, legal_name__startswith="Kalpana").first()
        if kal:
            cons = StockOwner.objects.create(organization=org, kind="consignment", name=f"{kal} (consignment)", supplier=kal,
                                             agreement_reference="Consignment letter KOS-2026-01", ownership_transfer_rule="Ownership passes to Click when issued from stock")
            stock.move(org, kind="opening", item=box, quantity=100, owner=cons, to_location=bins["HYD-CWH"]["A-01-01"], unit_cost="0", note="Consignment stock (dev seed)",
                       reference=("inventory.opening", "dev-seed", "Dev opening"), idempotency_key="dev-open-cons-box")

    def _procurement(self, org, people):
        """DEVELOPMENT procurement data: suppliers, a contract, a recurring purchase, an approved request and an open RFQ."""
        from apps.finance.ledger import next_number
        from apps.procurement import services as proc
        from apps.procurement.models import (EventSupplier, ProcurementCategory, ProcurementContract, PurchaseRequest, PurchaseRequestLine, RecurringPurchase,
                                             SourcingEvent, SourcingLine, Supplier)

        if Supplier.objects.filter(organization=org).exists():
            return
        cat = {c.code: c for c in ProcurementCategory.objects.filter(organization=org)}
        kabir, pooja, arjun = people["kabir.malhotra@click.dev"], people["pooja.shah@click.dev"], people["arjun.kumar@click.dev"]
        ok = {"status": "verified", "by": "Development seed", "at": timezone.now().isoformat(), "note": ""}
        sup = {}
        for key, name, typ, cats, pref, city in (("dell", "Dell Technologies India Pvt Ltd", "manufacturer", ["TECH-HW"], "preferred", "Bengaluru"),
                                                  ("lenovo", "Lenovo India Pvt Ltd", "manufacturer", ["TECH-HW"], "approved", "Bengaluru"),
                                                  ("kalpana", "Kalpana Office Supplies", "retailer", ["OFF-STAT", "OFF-CONS"], "preferred", "Hyderabad"),
                                                  ("cloud", "CloudServe India Pvt Ltd", "technology", ["TECH-CLOUD"], "approved", "Hyderabad")):
            s = Supplier.objects.create(organization=org, code=next_number(org, "supplier"), legal_name=name, supplier_type=typ, status="active", preference=pref,
                                        city=city, email=f"sales@{key}.example", tax_id=f"36ABCDE{1000 + len(sup)}F1Z{len(sup)}", bank_last4=f"{4000 + len(sup)}",
                                        bank_ifsc="HDFC0000123", bank_verified=True, created_by=kabir, risk_level="low",
                                        verification={"legal_name": ok, "tax_registration": ok, "bank_account": ok})
            s.categories.set([cat[c] for c in cats])
            sup[key] = s
        Supplier.objects.create(organization=org, code=next_number(org, "supplier"), legal_name="Swift Prints & Signage", supplier_type="local", city="Hyderabad",
                                email="hello@swiftprints.example", created_by=pooja)  # registered, waiting for verification & onboarding
        today = timezone.localdate()
        c = ProcurementContract.objects.create(organization=org, number=next_number(org, "contract"), supplier=sup["cloud"], title="Cloud hosting — annual",
                                               contract_type="license", category=cat["TECH-CLOUD"], start_date=today - timedelta(days=320),
                                               end_date=today + timedelta(days=45), value=Decimal("540000"), auto_renew=False, notice_period_days=30, owner=kabir,
                                               slas="99.9% uptime; P1 response 30 minutes.")
        RecurringPurchase.objects.create(organization=org, number=next_number(org, "recurring"), title="Cloud hosting — monthly", supplier=sup["cloud"], contract=c,
                                         category=cat["TECH-CLOUD"], frequency="monthly", expected_amount=Decimal("45000"), next_date=today + timedelta(days=20),
                                         owner=kabir)
        pr = PurchaseRequest.objects.create(organization=org, number=next_number(org, "pr"), title="Laptops for new Hyderabad operations staff", requester=arjun,
                                            department=arjun.employee.department, org_unit=arjun.employee.org_unit, category=cat["TECH-HW"], request_type="hardware",
                                            expenditure="capex", justification="Three new operations executives join on the 1st; no spare laptops in the branch.",
                                            estimated_total=Decimal("210000"), status="approved", approved_at=timezone.now(), required_by=today + timedelta(days=14))
        PurchaseRequestLine.objects.create(request=pr, description="Business laptop, 16 GB RAM, 512 GB SSD", quantity=3, estimated_unit_cost=Decimal("70000"),
                                           line_total=Decimal("210000"))
        ev = SourcingEvent.objects.create(organization=org, number=next_number(org, "rfq"), kind="rfq", title=pr.title, purchase_request=pr, category=pr.category,
                                          description=pr.justification, response_deadline=timezone.now() + timedelta(days=5), criteria=proc.DEFAULT_CRITERIA["rfq"],
                                          owner=pooja, status="published", published_at=timezone.now(), delivery_location="Hyderabad Branch")
        SourcingLine.objects.create(event=ev, description="Business laptop, 16 GB RAM, 512 GB SSD", quantity=3)
        PurchaseRequest.objects.filter(pk=pr.pk).update(status="sourcing")
        for k in ("dell", "lenovo"):
            EventSupplier.objects.create(event=ev, supplier=sup[k])
        rf = RequestFactory().post("/")
        rf.user = pooja
        from apps.access.authz import load_context

        ctx = load_context(pooja)
        proc.record_quote(rf, ctx, ev, {"supplierId": str(sup["dell"].pk), "supplier_id": str(sup["dell"].pk), "quote_reference": "DL-88231", "delivery_days": 7,
                                        "warranty_months": 36, "payment_terms_days": 30, "valid_until": (today + timedelta(days=20)).isoformat(),
                                        "lines": [{"unit_price": "68500", "tax_rate": "18"}]})
        proc.record_quote(rf, ctx, ev, {"supplier_id": str(sup["lenovo"].pk), "quote_reference": "LN-2026-114", "delivery_days": 10, "warranty_months": 24,
                                        "payment_terms_days": 45, "valid_until": (today + timedelta(days=15)).isoformat(),
                                        "lines": [{"unit_price": "66200", "tax_rate": "18"}]})

    def _finance(self, org, people, depts):
        """DEVELOPMENT finance data: platform payments brought into the ledger, budgets, a bill and an overdue invoice."""
        from apps.access.authz import load_context
        from apps.finance import platform, services
        from apps.finance.ledger import default_entity, fiscal_year_of, next_number
        from apps.finance.models import BankAccount, Budget, BudgetLine, Invoice

        entity = default_entity(org)
        platform.sync(org)
        priya = people["priya.menon@click.dev"]
        req = RequestFactory().post("/")
        req.user = priya
        ctx = load_context(priya)
        bank = BankAccount.objects.filter(entity=entity, account_type="current").first()
        if bank and not bank.last4:
            bank.bank_name = "HDFC Bank (dev)"
            bank.save(update_fields=["bank_name"])
            services.set_bank_number(req, ctx, bank, "50200012345678", "HDFC0001234")
        fy = fiscal_year_of(entity, timezone.localdate())
        for code, name, amount, category in (("TECH", "Technology FY budget", Decimal("1200000"), "technology"),
                                              ("OPS", "Operations FY budget", Decimal("600000"), "operations"),
                                              ("MKT", "Marketing FY budget", Decimal("800000"), "marketing")):
            if depts.get(code) and not Budget.objects.filter(organization=org, department=depts[code], fiscal_year=fy).exists():
                b = Budget.objects.create(organization=org, entity=entity, number=next_number(org, "budget"), name=name, fiscal_year=fy,
                                          department=depts[code], category=category, owner=priya, status="active", notes="Development seed (pre-approved)")
                BudgetLine.objects.create(budget=b, amount=amount)
        if not Invoice.objects.filter(organization=org).exists():
            inv = services.create_invoice(req, ctx, {"party_name": "Acme Foods Pvt Ltd (dev)", "party_type": "customer", "revenue_type": "advertising",
                                                     "issue_date": (timezone.localdate() - timedelta(days=45)).isoformat(),
                                                     "due_date": (timezone.localdate() - timedelta(days=15)).isoformat(),
                                                     "lines": [{"description": "Sponsored placement — Hyderabad, October", "quantity": 1, "unit_price": "100000",
                                                                "account_key": "advertising_revenue",
                                                                "tax_rule_id": str(__import__("apps.finance.models", fromlist=["TaxRule"]).TaxRule.objects.get(organization=org, code="GST18").pk)}]},
                                          kind="customer_invoice")
            services.issue_invoice(req, ctx, inv)
            services.create_invoice(req, ctx, {"party_name": "CloudServe India (dev)", "party_type": "supplier", "supplier_invoice_number": "CS-2026-1101",
                                               "lines": [{"description": "Cloud hosting — November", "quantity": 1, "unit_price": "45000", "account_key": "technology"}]},
                                    kind="vendor_bill")

    def _hr(self, org, people, depts, units, desig):
        """DEVELOPMENT people & HR data: policies a real company would configure, and a little activity to look at."""
        from datetime import time

        from django.test import RequestFactory

        from apps.people import models as pm
        from apps.access.authz import context_for
        from apps.people.services import submit_leave
        from apps.workspace.models import Announcement

        today = timezone.now().date()
        emps = {e.work_email: e for e in Employee.objects.filter(organization=org)}
        for code, name, rank in (("L1", "Associate", 1), ("L2", "Senior Associate", 2), ("L3", "Lead", 3), ("L4", "Manager", 4), ("L5", "Head", 5), ("L6", "Executive", 6)):
            pm.JobLevel.objects.update_or_create(organization=org, code=code, defaults={"name": name, "rank": rank})
        std, _ = pm.WorkSchedule.objects.update_or_create(organization=org, name="Standard (Mon–Fri, 9:30–18:30)", defaults={
            "kind": "standard", "start_time": time(9, 30), "end_time": time(18, 30), "grace_minutes": 15, "working_days": [1, 2, 3, 4, 5], "is_default": True})
        pm.WorkSchedule.objects.update_or_create(organization=org, name="Operations shift (Mon–Sat, 8:00–17:00)", defaults={
            "kind": "shift", "start_time": time(8, 0), "end_time": time(17, 0), "grace_minutes": 10, "working_days": [1, 2, 3, 4, 5, 6]})
        Employee.objects.filter(organization=org, schedule__isnull=True).update(schedule=std)
        for code, name, paid, quota, hr_over, color in (("AL", "Annual leave", True, 18, 6, "#5b3df5"), ("SL", "Sick leave", True, 8, None, "#0b7f62"),
                                                       ("CL", "Casual leave", True, 6, None, "#1d5bd6"), ("UL", "Unpaid leave", False, 0, 5, "#a15c00")):
            pm.LeaveType.objects.update_or_create(organization=org, code=code, defaults={"name": name, "paid": paid, "annual_quota": quota,
                                                                                        "hr_approval_over_days": hr_over, "color": color})
        corp, _ = pm.HolidayCalendar.objects.get_or_create(organization=org, name="Click corporate holidays", org_unit=None)
        tg, _ = pm.HolidayCalendar.objects.get_or_create(organization=org, name="Telangana holidays", org_unit=units["TG"])
        for cal, d, name, opt in ((corp, date(today.year, 1, 26), "Republic Day", False), (corp, date(today.year, 8, 15), "Independence Day", False),
                                  (corp, date(today.year, 10, 2), "Gandhi Jayanti", False), (corp, date(today.year, 12, 25), "Christmas", True),
                                  (tg, date(today.year, 6, 2), "Telangana Formation Day", False)):
            pm.Holiday.objects.get_or_create(calendar=cal, date=d, name=name, defaults={"optional": opt})
        pm.ChecklistTemplate.objects.get_or_create(organization=org, kind="onboarding", name="Standard onboarding", defaults={"is_default": True, "steps": [
            {"title": "Collect signed offer and ID documents", "owner": "hr", "offset_days": -3},
            {"title": "Create Business OS account and email", "owner": "it", "offset_days": -2},
            {"title": "Prepare laptop and access card", "owner": "it", "offset_days": -1},
            {"title": "Welcome meeting and 30-60-90 plan", "owner": "manager", "offset_days": 0},
            {"title": "Complete policy acknowledgements", "owner": "employee", "offset_days": 2},
            {"title": "Payroll and bank setup", "owner": "finance", "offset_days": 3},
            {"title": "Probation goals agreed", "owner": "manager", "offset_days": 14}]})
        pm.ChecklistTemplate.objects.get_or_create(organization=org, kind="offboarding", name="Standard offboarding", defaults={"is_default": True, "steps": [
            {"title": "Knowledge transfer plan", "owner": "manager", "offset_days": 0},
            {"title": "Return laptop, access card and equipment", "owner": "it", "offset_days": 0},
            {"title": "Revoke system access on last day", "owner": "it", "offset_days": 0},
            {"title": "Finance clearance", "owner": "finance", "offset_days": 1},
            {"title": "HR clearance and exit interview", "owner": "hr", "offset_days": 1},
            {"title": "Final settlement", "owner": "finance", "offset_days": 30}]})
        for name, cat in (("Python", "technical"), ("SQL", "technical"), ("Customer communication", "soft"), ("Leadership", "soft"),
                          ("Logistics operations", "domain"), ("Telugu", "language")):
            pm.Skill.objects.get_or_create(organization=org, name=name, defaults={"category": cat})
        pol, _ = pm.Course.objects.get_or_create(organization=org, title="Information security essentials", defaults={"kind": "internal", "mandatory": True, "duration_hours": 1})
        pm.Course.objects.get_or_create(organization=org, title="Managing high-performing teams", defaults={"kind": "workshop", "duration_hours": 6})
        pm.BenefitPlan.objects.get_or_create(organization=org, name="Group health insurance", defaults={"kind": "insurance", "description": "Employee + family cover."})
        if not pm.Enrollment.objects.filter(course=pol).exists():
            for e in Employee.objects.filter(organization=org):
                pm.Enrollment.objects.get_or_create(course=pol, employee=e, defaults={"due_on": today + timedelta(days=10)})
        divya, lakshmi = emps.get("divya.patel@click.dev"), emps.get("lakshmi.rao@click.dev")
        if divya and not pm.Certification.objects.filter(employee=divya).exists():
            pm.Certification.objects.create(employee=divya, name="Forklift safety", provider="SafeWork", issued_on=today - timedelta(days=700),
                                            expires_on=today + timedelta(days=18))
        for e in (divya, lakshmi):
            if e:
                pv, _ = pm.EmployeePrivate.objects.get_or_create(employee=e)
                if e is divya:
                    pv.date_of_birth, pv.share_birthday = date(1997, (today + timedelta(days=3)).month, (today + timedelta(days=3)).day), True
                    pv.save()
        cycle, made = pm.ReviewCycle.objects.get_or_create(organization=org, name=f"H2 {today.year} review", defaults={
            "frequency": "half_yearly", "starts_on": today - timedelta(days=20), "ends_on": today + timedelta(days=40),
            "self_review_due": today + timedelta(days=5), "manager_review_due": today + timedelta(days=20), "status": "active"})
        if made:
            for e in Employee.objects.filter(organization=org, status__in=Employee.WORKING).select_related("manager__user"):
                if e.user_id:
                    pm.Review.objects.get_or_create(cycle=cycle, employee=e, reviewer=e.user, kind="self", defaults={"due_on": cycle.self_review_due})
                if e.manager_id and e.manager.user_id:
                    pm.Review.objects.get_or_create(cycle=cycle, employee=e, reviewer=e.manager.user, kind="manager", defaults={"due_on": cycle.manager_review_due})
            company = pm.Goal.objects.create(organization=org, level="company", title="Grow monthly active customers 30%", kind="okr", metric="MAU growth %",
                                             target=30, current=12, cycle=cycle)
            ops = pm.Goal.objects.create(organization=org, level="department", department=depts["OPS"], parent=company, title="On-time delivery above 95%",
                                         metric="On-time %", target=95, current=91, cycle=cycle)
            if divya:
                pm.Goal.objects.create(organization=org, level="employee", employee=divya, parent=ops, title="Resolve delivery exceptions within 2 hours",
                                       metric="Median hours", target=2, current=3, cycle=cycle, status="at_risk")
        if not pm.Position.objects.filter(organization=org).exists():
            pos = pm.Position.objects.create(organization=org, title="Senior Software Engineer", department=depts["TECH"], org_unit=units["CORP"],
                                             designation=desig["ENG"], headcount=2, salary_min=1800000, salary_max=2600000, status="open",
                                             reporting_manager=emps.get("vikram.shah@click.dev"),
                                             description="Build Click platform services.")
            opening = pm.JobOpening.objects.create(organization=org, position=pos, title=pos.title, openings=2, status="open",
                                                   recruiter=people.get("neha.joshi@click.dev"), hiring_manager=emps.get("vikram.shah@click.dev"),
                                                   opened_on=today - timedelta(days=14))
            for name, title, stage, yrs in (("Aditya Varma", "Backend Engineer", "interview", 5), ("Sana Qureshi", "Software Engineer II", "screening", 4),
                                            ("Ravi Teja", "Senior Developer", "applied", 7), ("Meghana S", "SDE", "shortlisted", 3)):
                c = pm.Candidate.objects.create(organization=org, full_name=name, current_title=title, experience_years=yrs, source="Careers page",
                                                skills=["Python", "Django", "PostgreSQL"], consent_on=today - timedelta(days=10), email=f"{name.split()[0].lower()}@example.dev")
                pm.Application.objects.create(organization=org, candidate=c, opening=opening, stage=stage)
            pm.Position.objects.create(organization=org, title="Operations Associate", department=depts["OPS"], org_unit=units["HYD-BR"], headcount=3,
                                       worker_type="field_worker", status="draft", reporting_manager=emps.get("arjun.kumar@click.dev"))
            pm.HeadcountPlan.objects.get_or_create(department=depts["TECH"], org_unit=None, period=f"FY{today.year + 1}",
                                                   defaults={"organization": org, "approved": 6, "planned": 8})
        if divya and not pm.AttendanceRecord.objects.filter(employee=divya).exists():
            tz = timezone.get_current_timezone()
            from datetime import datetime

            for back in range(1, 8):
                d = today - timedelta(days=back)
                if d.isoweekday() > 5:
                    continue
                late = back == 2
                pm.AttendanceRecord.objects.create(employee=divya, date=d, check_in=datetime.combine(d, time(9, 58 if late else 9, 20), tzinfo=tz),
                                                   check_out=None if back == 1 else datetime.combine(d, time(18, 40), tzinfo=tz), late=late)
        if lakshmi and not pm.LeaveRequest.objects.filter(employee=lakshmi).exists():
            rf = RequestFactory().post("/")
            rf.user = lakshmi.user
            start = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
            submit_leave(rf, context_for(rf), lakshmi,
                         pm.LeaveType.objects.get(organization=org, code="AL"), start, start + timedelta(days=1), "", "Family function")
        if not Announcement.objects.filter(organization=org).exists():
            Announcement.objects.create(organization=org, title="Welcome to Click Business OS", category="feature", priority="important",
                                        body="Home now shows your priorities, approvals, alerts and business pulse in one place. Press Ctrl+K to search anything.",
                                        starts_at=timezone.now() - timedelta(hours=1), created_by=people.get("vikram.shah@click.dev"))
            Announcement.objects.create(organization=org, title="Scheduled maintenance this Sunday", category="maintenance", priority="normal",
                                        body="Business OS will be unavailable on Sunday 02:00–03:00 IST.", requires_ack=True,
                                        starts_at=timezone.now() - timedelta(hours=1), ends_at=timezone.now() + timedelta(days=5),
                                        created_by=people.get("vikram.shah@click.dev"))

    def _samples(self, org, people):
        from apps.workflows.engine import submit
        from apps.workflows.models import ApprovalRequest, Task

        divya, arjun, rohit = people["divya.patel@click.dev"], people["arjun.kumar@click.dev"], people["rohit.gupta@click.dev"]
        now = timezone.now()
        if not Task.objects.filter(assignee=divya).exists():
            Task.objects.create(organization=org, title="Close yesterday’s delivery exceptions", assignee=divya, created_by=arjun,
                                priority="high", due_at=now + timedelta(hours=6))
            Task.objects.create(organization=org, title="Update the Hyderabad shift roster", assignee=divya, created_by=arjun,
                                due_at=now + timedelta(days=3))
            Task.objects.create(organization=org, title="Review partner onboarding checklist", assignee=divya, created_by=divya,
                                priority="low", due_at=now - timedelta(days=1))
        if not ApprovalRequest.objects.filter(organization=org).exists():
            rf = RequestFactory()
            for user, title, amount in ((divya, "Client visit travel — Hyderabad", Decimal("12500")),
                                        (rohit, "Delhi branch printer replacement", Decimal("18900")),
                                        (divya, "Partner meet-up venue booking", Decimal("68000"))):
                req = rf.post("/")
                req.user = user
                submit(req, "finance.expense", title=title, amount=amount, description="Development sample request.")
