from dataclasses import dataclass
from datetime import datetime

from soundcld.resource.base import BaseData


@dataclass
class BasicEmail(BaseData):
    address: str
    confirmed: bool
    id: int
    kind: str
    last_modified: datetime
    primary: bool
    urn: str
    user_id: str
