from __future__ import annotations

from sync.notebook_renderer import render_notebook_html


def test_render_notebook_markdown_math_code_and_outputs():
    nb = {
        "metadata": {"language_info": {"name": "python"}},
        "cells": [
            {
                "cell_type": "markdown",
                "source": [
                    "# Gradient Descent\n",
                    "Loss is $L(\\theta) = \\frac{1}{2}(y - \\hat{y})^2$.\n",
                    "<script>alert('xss')</script>",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["x = 42\n", "print('Answer:', x)"],
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": ["Answer: 42\n"]},
                    {
                        "output_type": "display_data",
                        "data": {"image/png": "iVBORw0KGgo="},
                    },
                    {
                        "output_type": "execute_result",
                        "data": {
                            "text/html": "<div onclick='evil()'>Safe table</div><script>bad()</script>"
                        },
                    },
                ],
            },
            {
                "cell_type": "code",
                "execution_count": 2,
                "source": ["1 / 0"],
                "outputs": [
                    {
                        "output_type": "error",
                        "ename": "ZeroDivisionError",
                        "evalue": "division by zero",
                        "traceback": ["\x1b[0;31mZeroDivisionError\x1b[0m: division by zero"],
                    }
                ],
            },
        ],
    }

    html_out = render_notebook_html(
        notebook_data=nb,
        title="Intro Lab",
        colab_url="https://colab.research.google.com/github/xiaodongf/ai-class/blob/main/site/content/notebooks/01_lab.ipynb",
        download_url="/download/notebooks/01_lab.ipynb",
    )

    assert "<h1>Gradient Descent</h1>" in html_out
    assert r"$L(\theta) = \frac{1}{2}(y - \hat{y})^2$" in html_out
    assert "alert('xss')" not in html_out
    assert "bad()" not in html_out
    assert "onclick=" not in html_out
    assert "Safe table" in html_out
    assert "In [1]:" in html_out
    assert "Answer: 42" in html_out
    assert "data:image/png;base64,iVBORw0KGgo=" in html_out
    assert "ZeroDivisionError: division by zero" in html_out
    assert "\x1b[" not in html_out
    assert "Open in Colab" in html_out
    assert "Download .ipynb" in html_out
    assert "drive.google.com" not in html_out
