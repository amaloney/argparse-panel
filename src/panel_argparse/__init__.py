import argparse
import datetime as dt
from typing import Any

import numpy as np
import pandas as pd
import panel_material_ui as pmui
import param
from panel.widget import Widget


class ArgparseParameterized(param.Parameterized):
    """Parameterize an `argparse.Namespace` object into Panel widgets.

    Args:
        argument_parser (argparse.ArgumentParser): The argparse argument parser.
    """

    is_processing = param.Boolean(default=False, doc="Flag to indicate if the GUI is processing")
    domain_specs = param.Dict(default=None, doc="Data used to customize widgets based on domain knowledge.")
    required_params = param.List(default=[], doc="List of required widgets.")
    file_upload_params = param.List(default=[], doc="List of widgets that may need a file upload.")
    argparse_prog = param.String(default=None, doc="The name of the app.")
    argparse_description = param.String(default=None, doc="The description of the app.")
    argparse_epilog = param.String(default=None, doc="App epilog.")

    def __init__(self, argument_parser: argparse.ArgumentParser, **params: Any) -> None:
        self.ap = argument_parser
        self.argparse_program_name = self.ap.prog
        self.argparse_description = self.ap.description
        self.argparse_epilog = self.ap.epilog
        self.positional_args = {obj.dest: obj for obj in self.ap._positionals._group_actions}
        self.optional_args = {obj.dest: obj for obj in self.ap._optionals._group_actions}
        self.args = {
            obj.dest: obj
            for obj in self.ap._positionals._group_actions + self.ap._optionals._group_actions
            if obj.dest not in ["help", "name"]
        }
        self.parse_args()
        self.create_widgets()
        super().__init__(**params)

    def widgets(self) -> dict[str, Widget]:
        """Create parameterized Panel widgets based on arguments defined in argparse.

        Returns:
        dict[str, Widget]: A dictionary where the keys are widget names composed of
            argument names, e.g. `arg_widget`, and the values are the Panel widget object.
        """
        ignored_widgets = [
            # Panel generated params
            "name_widget",
            # panel-argparse internal params,
            # or text objects that should be rendered as text in the HTML app
            "is_processing_widget",
            "argparse_program_name_widget",
            "argparse_description_widget",
            "argparse_epilog_widget",
        ]
        return {
            key: value for key, value in vars(self).items() if key not in ignored_widgets and key.endswith("_widget")
        }

    def find_step_size(self, choices: list[int | float]) -> int | float | None:
        """Find the step size between numerical values in the `choices` argument for argparse.

        Args:
            choices (list[int | float]): See the description of the
                [choices](https://docs.python.org/3/library/argparse.html#choices) argument from argparse.

        Returns:
            `None` or a numeric value of the difference between the different choices given to argparse.
        """
        try:
            diffs = pd.Series(choices[1:]) - pd.Series(choices[:-1])
        except TypeError:
            return None

        diff_type = None
        if np.issubdtype(diffs.values.dtype, np.integer):
            diff_type = int
        elif np.issubdtype(diffs.values.dtype, np.floating):
            diff_type = float

        # Ignore any objects that are not floats or integers
        if diff_type is None:
            return None

        # FIXME: This is an assumption that the difference that occurs most often is the step size.
        counts = diffs.value_counts(dropna=False).reset_index()
        diff_mode = counts.loc[0, "index"]
        step = diff_type(diff_mode)
        return step

    def parse_args(self) -> None:
        """Parse the given arguments and set them as class attributes."""
        for arg_name, arg_options in self.args.items():
            param_name = f"{arg_name}"
            default = arg_options.default
            doc = arg_options.help
            choices = arg_options.choices
            bounds = None if choices is None else (choices[0], choices[-1])
            step = None if choices is None else self.find_step_size(choices)
            required = arg_options.required
            if arg_options.nargs == "?":
                self.file_upload_params.append(param_name)

            # Required params
            if default is None and required:
                self.required_params.append(param_name)
                if arg_options.type.__name__ == "str":
                    param_obj = param.String(default=None, doc=doc)
                    self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                    continue

                if arg_options.type.__name__ == "date":
                    param_obj = param.Date(default=None, doc=doc)
                    self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                    continue

            # Optional params
            if default is None and not required:
                # Assume it should be a string
                param_obj = param.String(default=None, doc=doc)
                self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                continue
            if isinstance(default, bool):
                param_obj = param.Boolean(default=default, doc=doc)
                self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                continue
            if isinstance(default, int):
                param_obj = param.Integer(default=default, doc=doc, bounds=bounds, step=step)
                self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                continue
            if isinstance(default, str):
                # Check if the string can be interpreted as a number
                try:
                    default = int(default) if default.isdigit() else float(default)
                    param_obj = param.Number(default=default, doc=doc, bounds=bounds, step=step)
                    self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                    continue
                except ValueError as _:
                    # Check if the string can be interpreted as a date
                    try:
                        default = pd.to_datetime(default).date()
                        param_obj = param.Date(default=default, doc=doc)
                        self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                    except ValueError as _:
                        param_obj = param.String(default=default, doc=doc)
                        self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                        continue
            if isinstance(default, dt.date):
                param_obj = param.CalendarDate(default=default, doc=doc, bounds=bounds)
                self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                continue
            if isinstance(default, float):
                param_obj = param.Number(default=default, doc=doc, bounds=bounds, step=step)
                self.param.add_parameter(param_name=param_name, param_obj=param_obj)
                continue

    def create_widgets(self) -> None:
        """Create Panel Material UI widgets based on param class attributes."""
        for key, dict_ in self.param.schema().items():
            # Force the title of the widget back to what the CLI's names are
            title = dict_["title"].lower().replace(" ", "_")
            param_type = (
                [item.get("type", None) for item in dict_.get("anyOf") if item["type"] != "null"]
                if "anyOf" in dict_
                else [dict_.get("type")]
            )[0]
            param_format = (
                [item.get("format", None) for item in dict_.get("anyOf") if item["type"] != "null"]
                if "anyOf" in dict_
                else [dict_.get("type")]
            )[0]
            if title in self.file_upload_params:
                param_format = "file-upload"

            label = title
            placeholder = self.param[title].doc
            sx = {}
            description = self.param[title].doc
            widget_kwargs = {}
            if self.domain_specs is not None:
                label = (
                    self.domain_specs.get("labels", {}).get(key)
                    if self.domain_specs.get("labels", {}).get(key) is not None
                    else title
                )
                placeholder = (
                    self.domain_specs.get("placeholders", {}).get(key)
                    if self.domain_specs.get("placeholders", {}).get(key) is not None
                    else self.param[title].doc
                )
                sx = (
                    self.domain_specs.get("sx", {}).get(key)
                    if self.domain_specs.get("sx", {}).get(key) is not None
                    else {}
                )
                description = (
                    self.domain_specs.get("helps", {}).get(key)
                    if self.domain_specs.get("helps", {}).get(key) is not None
                    else self.param[title].doc
                )
                widget_kwargs = (
                    self.domain_specs.get("widgets", {}).get(key)
                    if self.domain_specs.get("widgets", {}).get(key) is not None
                    else {}
                )

            if param_type == "string" and param_format not in ["date", "date-time"]:
                setattr(
                    self,
                    f"{title}_widget",
                    pmui.TextInput.from_param(
                        getattr(self.param, title),
                        label=label,
                        placeholder=placeholder,
                        description=description,
                        sizing_mode="stretch_width",
                        sx=sx,
                        color="success" if not title in self.required_params else "error",
                        disabled=self.param.is_processing,
                        **widget_kwargs,
                    ),
                )
            if param_type == "string" and param_format in ["date", "date-time"]:
                param_obj = getattr(self.param, title)
                if not param_obj.time_dependent:
                    setattr(
                        self,
                        f"{title}_widget",
                        pmui.DatePicker.from_param(
                            getattr(self.param, title),
                            label=label,
                            description=description,
                            sizing_mode="stretch_width",
                            sx=sx,
                            disabled=self.param.is_processing,
                            **widget_kwargs,
                        ),
                    )
                else:
                    setattr(
                        self,
                        f"{title}_widget",
                        pmui.DatetimePicker.from_param(
                            getattr(self.param, title),
                            label=label,
                            description=description,
                            sizing_mode="stretch_width",
                            sx=sx,
                            disabled=self.param.is_processing,
                            **widget_kwargs,
                        ),
                    )
            if param_type == "string" and param_format == "file-upload":
                setattr(
                    self,
                    f"{title}_widget",
                    pmui.ChatAreaInput.from_param(
                        getattr(self.param, title),
                        label=label,
                        placeholder=description,
                        sizing_mode="stretch_width",
                        sx=sx,
                        disabled=self.param.is_processing,
                        **widget_kwargs,
                    ),
                )
            elif param_type == "boolean":
                setattr(
                    self,
                    f"{title}_widget",
                    pmui.Switch.from_param(
                        getattr(self.param, title),
                        label=label,
                        description=description,
                        color="success" if not title in self.required_params else "error",
                        sx=sx,
                        disabled=self.param.is_processing,
                        **widget_kwargs,
                    ),
                )
            elif param_type == "number":
                setattr(
                    self,
                    f"{title}_widget",
                    pmui.FloatSlider.from_param(
                        getattr(self.param, title),
                        label=label,
                        description=description,
                        sizing_mode="stretch_width",
                        color="success" if not title in self.required_params else "error",
                        sx=sx,
                        disabled=self.param.is_processing,
                        **widget_kwargs,
                    ),
                )
            elif param_type == "integer":
                setattr(
                    self,
                    f"{title}_widget",
                    pmui.IntInput.from_param(
                        getattr(self.param, title),
                        label=label,
                        description=description,
                        sizing_mode="stretch_width",
                        sx=sx,
                        disabled=self.param.is_processing,
                        **widget_kwargs,
                    ),
                )
