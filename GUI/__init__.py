"""Tkinter front end for the one-pass SIC/XE assembler.

Imports are lazy so that pure helpers such as :mod:`GUI.step_model` can be
imported (and unit tested) on machines without Tkinter.
"""

__all__ = ["Workbench", "launch", "StepperView", "StepperWindow", "launch_stepper"]


def __getattr__(name):
    if name in ("Workbench", "launch"):
        from . import workbench

        return getattr(workbench, name)
    if name in ("StepperView", "StepperWindow", "launch_stepper"):
        from . import stepper

        return getattr(stepper, name)
    raise AttributeError(name)
