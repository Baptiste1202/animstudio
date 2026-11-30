"""Budget guard: every paid action is estimated first; above a threshold, or when it would
exceed the project budget, the UI must send an explicit confirmation."""

from __future__ import annotations

from dataclasses import dataclass

from animstudio.core.config import AppConfig
from animstudio.core.costs import CostLog
from animstudio.core.schemas import Project


@dataclass
class BudgetCheck:
    estimate_usd: float
    spent_usd: float
    budget_usd: float
    needs_confirmation: bool
    over_budget: bool
    message: str


class ConfirmationRequired(RuntimeError):
    def __init__(self, check: BudgetCheck):
        super().__init__(check.message)
        self.check = check


def check_budget(cfg: AppConfig, costs: CostLog, project: Project, estimate_usd: float) -> BudgetCheck:
    budget = project.budget_usd if project.budget_usd is not None else cfg.budget.default_project_usd
    spent = costs.total(project.id)
    over = spent + estimate_usd > budget
    confirm = over or estimate_usd > cfg.budget.confirm_above_usd
    if over:
        msg = (f"Budget AnimStudio du projet (pas ton solde RunPod) : cette action (~{estimate_usd:.2f} $) "
               f"le ferait dépasser ({spent:.2f} $ déjà dépensés sur {budget:.2f} $ prévus).")
    elif confirm:
        msg = f"Cette action coûte environ {estimate_usd:.2f} $."
    else:
        msg = ""
    return BudgetCheck(round(estimate_usd, 4), round(spent, 4), budget, confirm, over, msg)


def guard(cfg: AppConfig, costs: CostLog, project: Project, estimate_usd: float, confirmed: bool) -> BudgetCheck:
    check = check_budget(cfg, costs, project, estimate_usd)
    if check.needs_confirmation and not confirmed:
        raise ConfirmationRequired(check)
    return check
