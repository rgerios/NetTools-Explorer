"""Public dates of the end of security updates, as the makers announced them.
Paid extensions are not counted. A system that is not here is not judged."""

import re
from datetime import date
from typing import Optional

_DATES = (
    (r"Windows Server 2008|Windows 7", date(2020, 1, 14)), (r"Windows Server 2012", date(2023, 10, 10)), (r"Windows Server 2016", date(2027, 1, 12)),
    (r"Windows Server 2019", date(2029, 1, 9)), (r"Windows Server 2022", date(2031, 10, 14)), (r"Windows Server 2003", date(2015, 7, 14)), (r"Windows XP", date(2014, 4, 8)),
    (r"CentOS (Linux )?(release )?6\b", date(2020, 11, 30)), (r"CentOS (Linux )?(release )?7\b", date(2024, 6, 30)), (r"CentOS Linux (release )?8\b", date(2021, 12, 31)), (r"CentOS Stream (release )?8\b", date(2024, 5, 31)),
    (r"Ubuntu 16\.04", date(2021, 4, 30)), (r"Ubuntu 18\.04", date(2023, 5, 31)), (r"Ubuntu 20\.04", date(2025, 5, 31)),
    (r"Debian GNU/Linux 9\b", date(2022, 6, 30)), (r"Debian GNU/Linux 10\b", date(2024, 6, 30)), (r"Debian GNU/Linux 11\b", date(2026, 8, 31)), (r"Debian GNU/Linux 12\b", date(2028, 6, 30)),
    (r"ESXi 5\.", date(2018, 9, 19)), (r"ESXi 6\.0", date(2020, 3, 12)), (r"ESXi 6\.[57]", date(2022, 10, 15)), (r"ESXi 7\.", date(2025, 10, 2)), (r"ESXi 8\.", date(2027, 10, 11)),
    (r"Proxmox VE 6\b", date(2022, 9, 30)), (r"Proxmox VE 7\b", date(2024, 7, 31)), (r"Proxmox VE 8\b", date(2026, 8, 31)),
)


def end_of_support(system: Optional[str]) -> Optional[date]:
    # "Windows 7 ou Server 2008 R2" is a guess of Proxmox, not a version.
    if not system or " ou " in system:
        return None
    return next((day for pattern, day in _DATES if re.search(pattern, system, re.IGNORECASE)), None)
