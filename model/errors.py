"""Error collection for the assembler (R8).

The assembler never raises for bad source code.  Every problem is recorded with
the source line it belongs to, so the trace file and the GUI can show it.  A
statement that has an error still advances LOCCTR by the size it would have
had (see the main loop in ``model.assembler``).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AssemblyError:
    """One error or warning message, optionally tied to a source line."""

    line_number: int | None
    message: str

    def __str__(self) -> str:
        if self.line_number is None:
            return self.message
        return f"line {self.line_number}: {self.message}"


class ErrorLog:
    """An ordered list of :class:`AssemblyError` objects."""

    def __init__(self) -> None:
        self._errors: list[AssemblyError] = []

    def add(self, line_number: int | None, message: str) -> AssemblyError:
        error = AssemblyError(line_number, message)
        self._errors.append(error)
        return error

    def extend(self, errors: list[AssemblyError]) -> None:
        self._errors.extend(errors)

    @property
    def errors(self) -> list[AssemblyError]:
        return list(self._errors)

    def __len__(self) -> int:
        return len(self._errors)

    def __bool__(self) -> bool:
        return bool(self._errors)

    def messages(self) -> list[str]:
        return [str(error) for error in self._errors]
