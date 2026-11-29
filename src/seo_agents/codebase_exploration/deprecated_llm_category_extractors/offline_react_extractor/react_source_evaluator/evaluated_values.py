"""Values the React source evaluator produces for JavaScript it interprets (each class names what it models).

    UnknownEvaluatedValue / UNKNOWN  a value the evaluator will not interpret
    EvaluatedJsFunction              a JS function or component: its syntax node, closure environment and module
    EvaluatedJsxElement              a rendered JSX element (tag, attrs, children, source position, data bindings)
    EvaluatedStateSetter             the setter half of a React useState pair (writes into its environment)
    EvaluatedFetchResponse           the Response of a local public-file fetch (its text)
    EvaluatedJsPromise               a Promise already resolved to its value

UNKNOWN is falsy and marks anything the evaluator will not interpret (it becomes a coverage gap).
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from dataclasses import dataclass


class UnknownEvaluatedValue:
    """Falsy marker for a value the evaluator does not interpret."""

    def __bool__(self):
        return False


UNKNOWN = UnknownEvaluatedValue()


@dataclass
class EvaluatedJsFunction:
    """A JS function or component: its syntax node, closure environment and module."""

    node: object
    env: dict
    module: object


@dataclass
class EvaluatedJsxElement:
    """A rendered JSX element with its source position, list key, data bindings and interaction state."""

    tag: str
    attrs: dict
    children: list
    file: str
    line: int
    key: str
    bindings: list
    state: str = 'initial'


@dataclass
class EvaluatedStateSetter:
    """The setter of a React useState pair: applying it writes `name` into `env`."""

    env: dict
    name: str


@dataclass
class EvaluatedFetchResponse:
    """The Response of a local public-file fetch; `value` is the file text."""

    value: object


@dataclass
class EvaluatedJsPromise:
    """A Promise already resolved to `value`."""

    value: object
