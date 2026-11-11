"""Expand only the complete source-declared main-item/topping row grammar."""
import math
import re

import pandas as pd

from src.agent.canonical import parse_number
from src.evaluator import normalize_string


def expand_compound_lines(lines, readme, columns, source):
    required = {'item_name', 'amount', 'qty', 'unit', 'unit_price'}
    if not required <= columns.keys():
        return lines
    contract = (
        f'topping có thể ghi chung ô với món ở cột **{columns["item_name"]}**, nối bằng " + ", '
        'tên topping không kèm chữ "Topping"; số đứng trước tên topping là số phần '
        '(không ghi số là 1 phần), tiền topping ghi trong ngoặc và đã cộng vào '
        f'**{columns["amount"]}** của dòng đó. Số lượng, giá và đơn vị của dòng là của món.')
    if not any(normalize_string(c.get('title') or '') == 'topping'
               and normalize_string(c['text']) == normalize_string(contract)
               for c in readme.get('conventions', [])):
        return lines
    rows = []
    for index, original in lines.iterrows():
        row = original.to_dict()
        name = row.get('item_name')
        row.update(source_line=f'{source}|{index}', component_index=0, source_item_name=name)
        if isinstance(name, str) and (name.startswith('+ ') or name.endswith(' +')):
            raise ValueError('compound item has an empty component')
        parts = name.split(' + ') if isinstance(name, str) else [name]
        if len(parts) == 1:
            rows.append(row)
            continue
        if not parts[0].strip() or pd.notna(row.get('item_id')):
            raise ValueError('compound item needs an unambiguous name-based main identity')
        if not math.isfinite(row['amount']) or row['amount'] < 0 or not math.isfinite(row['qty']) or row['qty'] < 0:
            raise ValueError('compound item requires nonnegative recorded amount and main quantity')
        children = []
        for position, token in enumerate(parts[1:], 1):
            match = re.fullmatch(r'(?:(\d+)\s+)?([^()]+?)\s*\(([^()]+)\)', token)
            parsed = parse_number(match[3]) if match else None
            count = int(match[1]) if match and match[1] else 1
            label = match[2].strip() if match else ''
            # A remaining number/symbol token is not a proved topping name.
            non_name_prefix = label and not any(c.isalpha() for c in label.split()[0])
            if (not match or not parsed or parsed[1] is not None or not math.isfinite(parsed[0])
                    or parsed[0] < 0 or count <= 0 or not label or non_name_prefix):
                raise ValueError('compound item has an invalid topping component')
            child = {**row, 'item_name': label, 'qty': count, 'qty_base': None,
                     'unit': 'phần', 'unit_price': parsed[0] / count, 'amount': parsed[0],
                     'component_index': position}
            for field in ('item_id', 'item_group', 'line_discount', 'cost', 'size', 'brand', 'rx', 'ingredient', 'model_line'):
                if field in child:
                    child[field] = None
            children.append(child)
        remaining = row['amount'] - sum(child['amount'] for child in children)
        if remaining < 0:
            raise ValueError('compound topping money exceeds its recorded line amount')
        rows.append({**row, 'item_name': parts[0].strip(), 'amount': remaining})
        rows.extend(children)
    return pd.DataFrame(rows) if rows else lines
