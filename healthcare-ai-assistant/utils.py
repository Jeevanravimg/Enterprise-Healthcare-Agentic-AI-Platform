import re
import pandas as pd


def render_response(answer, st):
    """
    Render AI response.
    If it contains a markdown table -> display dataframe.
    Otherwise render markdown.
    """

    if "|" not in answer:
        st.markdown(answer)
        return

    lines = answer.split("\n")

    table_lines = []

    for line in lines:
        if "|" in line:
            table_lines.append(line.strip())

    if len(table_lines) < 2:
        st.markdown(answer)
        return

    try:

        header = [c.strip() for c in table_lines[0].strip("|").split("|")]

        rows = []

        for row in table_lines[2:]:
            rows.append(
                [c.strip() for c in row.strip("|").split("|")]
            )

        df = pd.DataFrame(rows, columns=header)

        before_table = []

        after_table = []

        table_started = False

        for line in lines:

            if "|" in line:
                table_started = True
                continue

            if not table_started:
                before_table.append(line)

            else:
                after_table.append(line)

        if before_table:
            st.markdown("\n".join(before_table))

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        if after_table:
            st.markdown("\n".join(after_table))

    except Exception:

        st.markdown(answer)