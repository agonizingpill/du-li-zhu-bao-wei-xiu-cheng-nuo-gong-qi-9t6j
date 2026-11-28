from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]

class SubmitOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Text
    piece: Text
    backlog: int


class WithdrawOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Text


class ArchiveOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Text
    estimate: Text
