from typing import Annotated

from fastapi import Depends, Request

from atlas.bootstrap.runtime import Atlas


def get_runtime(request: Request) -> Atlas:
    return request.app.state.runtime


Runtime = Annotated[Atlas, Depends(get_runtime)]
