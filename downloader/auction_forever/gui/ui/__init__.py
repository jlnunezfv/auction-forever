"""Component library of the new interface (UX N-03, plan 25 §3.3).

Every colour comes from the tokens of gui/theme.py. No classic page uses these
components yet; they are adopted page by page in later PRs.
"""

from .chips import StatusChip
from .detail import DetailPanel
from .dialogs import ConfirmDialog
from .draft import DraftGuard
from .empty import EmptyState
from .fitcols import ColumnFit, ColumnRule
from .kpi import Kpi, KpiStrip
from .lists import Action, ActionList, Risk, RiskList
from .money import GoldParse, MoneyField, parse_gold
from .notice import LockedNotice, Notice
from .sync import LoadReceipt, SyncChip, SyncModel, SyncView
from .toast import Toast, show_toast

__all__ = ["StatusChip", "SyncChip", "SyncModel", "SyncView", "LoadReceipt", "KpiStrip", "Kpi",
           "Notice", "LockedNotice", "ActionList", "Action", "RiskList", "Risk", "DetailPanel",
           "MoneyField", "parse_gold", "GoldParse", "DraftGuard", "ConfirmDialog", "Toast",
           "show_toast", "EmptyState", "ColumnFit", "ColumnRule"]
