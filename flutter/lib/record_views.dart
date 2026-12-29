part of 'controls.dart';

// Rendering starts after projection. Never use the input rows again, even
// for accessibility text, labels, identity or local selection.
// Filter only the already projected page. Neither the caller's raw cells
// nor a reader callback are available to this widget.
class _PageSearch extends StatefulWidget {
  const _PageSearch({
    required super.key,
    required this.view,
    required this.page,
    required this.render,
    required this.inert,
    required this.title,
  });
  final _RecordView view;
  final Key page;
  final Widget Function(_RecordView) render;
  final bool inert;
  final String? title;
  @override
  State<_PageSearch> createState() => _PageSearchState();
}

class _PageSearchState extends State<_PageSearch> {
  final input = TextEditingController();
  final focus = FocusNode();
  int generation = 0;

  @override
  void dispose() {
    input.dispose();
    focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final view = widget.view;
    final query = input.text.trim().toLowerCase();
    final positions = query.isEmpty
        ? null
        : [
            for (final (index, row) in view.rows.indexed)
              if (row.indexed.any(
                (cell) =>
                    (view.kind != 'chart' ||
                        cell.$1 == view.title ||
                        cell.$1 == view.metric) &&
                    cell.$2.toLowerCase().contains(query),
              ))
                index,
          ];
    // A filter can remove the chosen row even while a responsive view
    // has replaced the picker. Clearing the filter must not resurrect it.
    if (positions != null && !positions.contains(view.choice?.slot)) {
      view.choice?.slot = null;
    }
    final rows = positions == null
        ? view.rows
        : [for (final i in positions) view.rows[i]];
    final label = widget.title;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        Semantics(
          key: ValueKey(generation),
          container: true,
          child: TextField(
            controller: input,
            focusNode: focus,
            enabled: !widget.inert,
            autocorrect: false,
            enableSuggestions: false,
            autofillHints: null,
            textInputAction: TextInputAction.search,
            maxLength: 128,
            decoration: InputDecoration(
              label: Text(
                label == null || label.isEmpty
                    ? 'Search this page'
                    : 'Search this page · $label',
                overflow: TextOverflow.ellipsis,
              ),
              prefixIcon: const Icon(Icons.search),
              counterText: '',
              suffixIcon: input.text.isEmpty
                  ? null
                  : Tooltip(
                      richMessage: const WidgetSpan(
                        child: ExcludeSemantics(child: Text('Clear search')),
                      ),
                      excludeFromSemantics: true,
                      child: IconButton(
                        icon: const Icon(
                          Icons.clear,
                          semanticLabel: 'Clear search',
                        ),
                        onPressed: () {
                          // A pointer click can detach the browser editor
                          // while Flutter still considers it focused. Renew
                          // the semantics node too so the next input reaches
                          // the filter instead of only changing the DOM.
                          focus.unfocus();
                          setState(() {
                            input.clear();
                            generation++;
                          });
                          WidgetsBinding.instance.addPostFrameCallback((_) {
                            if (mounted && !widget.inert) focus.requestFocus();
                          });
                        },
                      ),
                    ),
            ),
            onChanged: (_) => setState(() {}),
          ),
        ),
        if (query.isNotEmpty)
          Semantics(
            liveRegion: true,
            child: Text(
              rows.isEmpty
                  ? 'No matches on this page.'
                  : '${rows.length} of ${view.rows.length} on this page',
            ),
          ),
        if (query.isEmpty || rows.isNotEmpty)
          // Invalidate local selection and pending copy on a new snapshot,
          // even if the filtered rows happen to have identical display text.
          KeyedSubtree(
            // A hovered bar belongs to this exact query and snapshot.
            key: view.kind == 'chart'
                ? ValueKey((widget.page, query))
                : widget.page,
            child: widget.render(
              _RecordView(
                view.kind,
                view.columns,
                rows,
                view.title,
                view.subtitle,
                view.time,
                view.metric,
                view.names,
                prefill: view.prefill,
                positions: positions,
                choice: view.choice,
                paged: view.paged,
              ),
            ),
          ),
      ],
    );
  }
}

Widget _jsonRecords(_RecordView view) {
  final text = const JsonEncoder.withIndent(
    '  ',
  ).convert([for (final row in view.rows) Map.fromIterables(view.names, row)]);
  return Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      const Text('JSON of this page’s display strings'),
      Semantics(
        container: true,
        excludeSemantics: true,
        label: text,
        child: SelectableText(
          text,
          style: const TextStyle(fontFamily: 'monospace'),
        ),
      ),
    ],
  );
}

// Parse the projected text exactly. Even one integer can exceed the
// JavaScript safe range, and rounding a binary float can lose decimal ties.
final _decimalSyntax = RegExp(
  r'^(-?)([0-9]+)(?:\.([0-9]+))?(?:[eE]([+-]?[0-9]{1,3}))?$',
);

(BigInt, int)? _decimalParts(String value) {
  if (value.length > 32) return null;
  final match = _decimalSyntax.firstMatch(value);
  if (match == null) return null;
  final fraction = match[3] ?? '';
  return (
    BigInt.parse('${match[1]}${match[2]}$fraction'),
    fraction.length - int.parse(match[4] ?? '0'),
  );
}

String? _fixedDecimal(String value, int places) {
  if (value == '—') return value;
  final parts = _decimalParts(value);
  if (parts == null) return null;
  final (digits, scale) = parts;
  final factor = BigInt.from(10).pow((scale - places).abs());
  // Round the magnitude half up, then restore the sign unless rounded to zero.
  final units = scale > places
      ? (digits.abs() + (factor >> 1)) ~/ factor
      : digits.abs() * factor;
  final sign = digits.isNegative && units != BigInt.zero ? '-' : '';
  if (places == 0) return '$sign$units';
  final text = units.toString().padLeft(places + 1, '0');
  final split = text.length - places;
  return '$sign${text.substring(0, split)}.${text.substring(split)}';
}

// Only mutate the new display projection. Local search, visible values
// and accessible labels consume these same strings. A new snapshot, a
// different target, and every other renderer start with the original rows.
bool _formatProjection(
  Object? rules,
  List<dynamic> fields,
  List<List<String>> rows,
) {
  if (rules is! Map) return false;
  for (final entry in rules.entries) {
    final index = fields.indexOf(entry.key);
    final places = entry.value;
    if (index < 0 || places is! int || places < 0 || places > 6) return false;
    for (final row in rows) {
      final display = _fixedDecimal(row[index], places);
      if (display == null) return false;
      row[index] = display;
    }
  }
  return true;
}

class _Total {
  BigInt _sum = BigInt.zero;
  int _places = 0;

  double? add(String value) {
    final parts = _decimalParts(value);
    if (parts == null) return null;
    final (digits, places) = parts;
    final amount = double.tryParse(value);
    if (amount == null || !amount.isFinite) return null;
    if (amount == 0 && digits != BigInt.zero) return null;
    if (places > _places) {
      _sum *= BigInt.from(10).pow(places - _places);
      _places = places;
    }
    _sum += digits * BigInt.from(10).pow(_places - places);
    return amount;
  }

  String get display {
    if (_places == 0) return _sum.toString();
    final digits = _sum.abs().toString().padLeft(_places + 1, '0');
    final split = digits.length - _places;
    final fraction = digits.substring(split).replaceFirst(RegExp(r'0+$'), '');
    final sign = _sum.isNegative ? '-' : '';
    return '$sign${digits.substring(0, split)}${fraction.isEmpty ? '' : '.$fraction'}';
  }
}

Widget _measures(_RecordView view, BuildContext context) {
  final rows = view.rows;
  final count = rows.length;
  final metric = view.metric;
  final amounts = <double?>[];
  final total = _Total();
  var largest = 0.0;
  var missing = 0;
  if (metric != null) {
    for (final row in rows) {
      if (row[metric] == '—') {
        amounts.add(null);
        missing++;
        continue;
      }
      final amount = total.add(row[metric]);
      if (amount == null) {
        return const Text(
          'Choose a numeric field with finite values for this view.',
        );
      }
      if (amount.abs() > largest) largest = amount.abs();
      amounts.add(amount);
    }
  }
  final text = Theme.of(context).textTheme;
  final colors = Theme.of(context).colorScheme;
  Widget bar(int i) {
    final name = view.title == null ? 'Record ${i + 1}' : rows[i][view.title!];
    final value = amounts[i];
    final display = value == null ? 'Missing' : rows[i][metric!];
    final ratio = value == null || largest == 0 ? 0.0 : value.abs() / largest;
    final negative = value != null && value < 0;
    final label = '$name, ${view.columns[metric!]}, $display';
    return Tooltip(
      key: ValueKey((i, label)),
      waitDuration: const Duration(milliseconds: 450),
      richMessage: WidgetSpan(child: ExcludeSemantics(child: Text(label))),
      excludeFromSemantics: true,
      child: Semantics(
        container: true,
        excludeSemantics: true,
        label: label,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 4,
          children: [
            Text('$name · $display'),
            SizedBox(
              height: 16,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final left in [true, false]) ...[
                    if (!left)
                      VerticalDivider(
                        width: 2,
                        thickness: 2,
                        color: colors.onSurface,
                      ),
                    Expanded(
                      child: ColoredBox(
                        color: colors.surfaceContainerHighest,
                        child: FractionallySizedBox(
                          widthFactor: left == negative ? ratio : 0,
                          alignment: left
                              ? Alignment.centerRight
                              : Alignment.centerLeft,
                          child: ColoredBox(
                            color: negative ? colors.tertiary : colors.primary,
                          ),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  return Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 10,
    children: [
      Text(
        '$count ${count == 1 ? 'record' : 'records'} on this page',
        style: text.titleMedium,
      ),
      if (metric != null) ...[
        if (view.kind == 'chart') ...[
          Text(
            '${view.columns[metric]} · Zero at center',
            style: text.labelLarge,
          ),
          for (var i = 0; i < count; i++) bar(i),
        ] else
          Text(
            '${view.columns[metric]} total · ${count == missing ? 'No values' : total.display}',
            style: text.headlineSmall,
          ),
        if (missing != 0)
          Text(
            '$missing missing ${missing == 1 ? 'value' : 'values'} excluded',
          ),
      ],
    ],
  );
}

class _SelectedRecords extends StatefulWidget {
  const _SelectedRecords({required this.view, required this.entry});
  final _RecordView view;
  final Widget Function(List<String>) entry;
  @override
  State<_SelectedRecords> createState() => _SelectedRecordsState();
}

class _SelectedRecordsState extends State<_SelectedRecords> {
  int? selected;
  Object page = Object();
  String? notice;
  DialogRoute<bool>? review;

  void _cancelPrefill() {
    final route = review;
    if (route == null) return;
    review = null;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (route.isActive) route.navigator?.removeRoute(route);
    });
  }

  @override
  void dispose() {
    _cancelPrefill();
    super.dispose();
  }

  int? _restoredSlot() {
    final view = widget.view;
    final slot = view.choice?.slot;
    if (view.kind != 'selection' || slot == null) return null;
    final index = view.positions?.indexOf(slot) ?? slot;
    return index >= 0 && index < view.rows.length ? index : null;
  }

  @override
  void initState() {
    super.initState();
    selected = _restoredSlot();
  }

  void _select(int? index) => setState(() {
    final view = widget.view;
    view.choice?.slot = index == null ? null : view.positions?[index] ?? index;
    selected = index;
    notice = null;
  });

  @override
  void didUpdateWidget(_SelectedRecords oldWidget) {
    super.didUpdateWidget(oldWidget);
    // The surrounding page key changes on every new snapshot. Within
    // that page a search may remove earlier rows, including duplicate
    // titles. Follow the exact slot, never search for a matching label.
    final a = oldWidget.view, b = widget.view;
    final mappingChanged =
        a.choice != b.choice ||
        a.kind != b.kind ||
        a.title != b.title ||
        a.subtitle != b.subtitle ||
        a.time != b.time ||
        a.prefill?.form != b.prefill?.form ||
        !mapEquals(a.prefill?.fields, b.prefill?.fields) ||
        !listEquals(a.names, b.names) ||
        !listEquals(a.columns, b.columns);
    if (mappingChanged ||
        !listEquals(a.positions, b.positions) ||
        a.rows.length != b.rows.length ||
        a.rows.indexed.any((row) => !listEquals(row.$2, b.rows[row.$1]))) {
      notice = review != null
          ? 'Records changed. Choose a record again.'
          : null;
      final pending = review != null;
      _cancelPrefill();
      final previous = selected;
      selected = null;
      if (b.kind == 'selection' && b.choice != null) {
        selected = _restoredSlot();
      } else if (!mappingChanged && !pending && previous != null) {
        final position = a.positions?[previous] ?? previous;
        final next = b.positions?.indexOf(position) ?? position;
        if (next >= 0 &&
            next < b.rows.length &&
            listEquals(a.rows[previous], b.rows[next])) {
          selected = next;
        }
      }
      page = Object();
    }
  }

  Future<void> _prefill(int index, HugPrefill link) async {
    if (review != null) return;
    final form = link.form.currentState;
    final ticket = page;
    final view = widget.view;
    // Only projected values appear in this review. Never recover a column
    // by indexing the adapter's original row.
    final values = {
      for (final entry in link.fields.entries)
        entry.key: view.rows[index][view.names.indexOf(entry.value)],
    };
    final before = form is _HugFormState ? form._inspectDraft(values) : null;
    if (form is! _HugFormState || before == null) {
      setState(
        () => notice =
            'Cannot copy these values. Check the form and its text fields.',
      );
      return;
    }
    final title = form.widget.form['title'];
    final generation = form._generation;
    final route = DialogRoute<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: const Text('Replace draft fields?'),
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          spacing: 12,
          children: [
            Text(
              'Only these fields in “$title” will change. Nothing will be submitted.',
            ),
            for (final entry in values.entries)
              Text(
                '${before[entry.key]!.label} (${entry.key})\n${jsonEncode(entry.value)}',
              ),
          ],
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Replace fields'),
          ),
        ],
      ),
    );
    review = route;
    final replace = await Navigator.of(context).push(route);
    if (!mounted || review != route) return;
    review = null;
    if (replace != true) return;
    if (page != ticket ||
        selected != index ||
        link.form.currentState != form ||
        form._generation != generation ||
        form.widget.form['title'] != title ||
        !mapEquals(before, form._inspectDraft(values))) {
      setState(() => notice = 'The draft changed. Review the fields again.');
      return;
    }
    form._replaceDraft(values);
    setState(
      () =>
          notice = 'Copied into “$title”. Review the draft before submitting.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final view = widget.view;
    final rows = view.rows;
    if (view.kind == 'calendar') return _calendar(context, view);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [
        const Text('Select a record on this page to see its details.'),
        Semantics(
          container: true,
          child: DropdownButton<int>(
            key: ObjectKey(page),
            isExpanded: true,
            value: selected,
            hint: const Text('Choose a record'),
            items: [
              for (final (i, row) in rows.indexed)
                DropdownMenuItem(
                  value: i,
                  child: Text(
                    '${i + 1} · ${row[view.title!]}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: _select,
          ),
        ),
        if (selected case final i?) ...[
          widget.entry(rows[i]),
          Wrap(
            spacing: 8,
            children: [
              if (view.prefill case final link?)
                OutlinedButton(
                  onPressed: () => _prefill(i, link),
                  child: const Text('Prefill form'),
                ),
              TextButton(
                onPressed: () => _select(null),
                child: const Text('Clear selection'),
              ),
            ],
          ),
        ],
        if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
      ],
    );
  }

  Widget _calendar(BuildContext context, _RecordView view) {
    final time = view.time!;
    final days = <DateTime?, List<int>>{};
    final months = <DateTime?, int>{};
    for (final (i, row) in view.rows.indexed) {
      final stamp = row[time];
      final day = _day(stamp);
      if (day == null && stamp != '—') {
        return const Text('Choose a date or timestamp for this calendar.');
      }
      (days[day] ??= []).add(i);
      months[day == null ? null : DateTime.utc(day.year, day.month)] ??= i;
    }
    final chosen = _day(view.rows[selected ?? 0][time]);
    final loc = MaterialLocalizations.of(context);
    final style = Theme.of(context).textTheme;
    final dates = months.keys.whereType<DateTime>().toList()..sort();
    final month = chosen == null
        ? null
        : DateTime.utc(chosen.year, chosen.month);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [
        const Text('Dates on this page'),
        if (months.length > 1)
          Wrap(
            spacing: 6,
            runSpacing: 4,
            children: [
              for (final candidate in [
                ...dates,
                if (months.containsKey(null)) null,
              ])
                ChoiceChip(
                  label: Text(
                    candidate == null
                        ? 'Undated'
                        : loc.formatMonthYear(candidate),
                  ),
                  selected: candidate == month,
                  onSelected: (_) =>
                      setState(() => selected = months[candidate]),
                ),
            ],
          )
        else if (month != null)
          Text(loc.formatMonthYear(month), style: style.titleMedium),
        if (month != null) _grid(context, month, days, chosen!),
        Semantics(
          container: true,
          headingLevel: 3,
          child: Text(
            chosen == null ? 'Undated' : loc.formatFullDate(chosen),
            style: style.titleMedium,
          ),
        ),
        for (final i in days[chosen]!)
          Semantics(
            container: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 6,
              children: [
                if (chosen != null)
                  Text(
                    view.rows[i][time],
                    semanticsLabel:
                        '${view.columns[time]}, ${view.rows[i][time]}',
                  ),
                widget.entry(view.rows[i]),
              ],
            ),
          ),
      ],
    );
  }

  Widget _grid(
    BuildContext context,
    DateTime month,
    Map<DateTime?, List<int>> days,
    DateTime selectedDay,
  ) {
    final loc = MaterialLocalizations.of(context);
    final count = DateUtils.getDaysInMonth(month.year, month.month);
    final first = (month.weekday - loc.firstDayOfWeekIndex) % 7;
    Widget cell(int n) {
      if (n < 1 || n > count) return const SizedBox.shrink();
      final date = DateTime.utc(month.year, month.month, n);
      final matches = days[date];
      if (matches == null) {
        return Center(child: ExcludeSemantics(child: Text('$n')));
      }
      final label =
          '${loc.formatFullDate(date)}, ${matches.length} ${matches.length == 1 ? 'record' : 'records'}';
      return Center(
        child: Semantics(
          selected: date == selectedDay,
          child: TextButton(
            style: TextButton.styleFrom(
              minimumSize: const Size(44, 44),
              padding: EdgeInsets.zero,
              backgroundColor: date == selectedDay
                  ? Theme.of(context).colorScheme.primaryContainer
                  : null,
            ),
            onPressed: () => setState(() => selected = matches.first),
            child: Text(
              '$n',
              semanticsLabel: label,
              style: const TextStyle(
                fontWeight: FontWeight.bold,
                decoration: TextDecoration.underline,
              ),
            ),
          ),
        ),
      );
    }

    final width = MediaQuery.textScalerOf(context)
        .scale(44)
        .clamp(48, 110)
        .toDouble();
    return LayoutBuilder(
      builder: (context, box) {
        // Do not hide the end of the week offscreen on a phone or in a
        // narrow pane. Give each populated date a complete touch target.
        if (box.maxWidth < width * 7) {
          return Wrap(
            spacing: 4,
            runSpacing: 4,
            children: [
              for (var n = 1; n <= count; n++)
                if (days.containsKey(DateTime.utc(month.year, month.month, n)))
                  SizedBox(width: width, child: cell(n)),
            ],
          );
        }
        return Table(
          defaultColumnWidth: FixedColumnWidth(width),
          defaultVerticalAlignment: TableCellVerticalAlignment.middle,
          children: [
            TableRow(
              children: [
                for (var i = 0; i < 7; i++)
                  Center(
                    child: ExcludeSemantics(
                      child: Text(
                        loc.narrowWeekdays[(i + loc.firstDayOfWeekIndex) % 7],
                      ),
                    ),
                  ),
              ],
            ),
            for (var start = 1 - first; start <= count; start += 7)
              TableRow(
                children: [
                  for (var offset = 0; offset < 7; offset++)
                    cell(start + offset),
                ],
              ),
          ],
        );
      },
    );
  }
}

// Preserve the source's calendar date. Parsing as a zoned instant first
// could shift late-night records across a date boundary.
DateTime? _day(String stamp) {
  final parts = RegExp(
    r'^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[ T](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.\d{1,6})?)?(?:Z| UTC|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.\d{1,6})?)?)?)?$',
  ).firstMatch(stamp);
  if (parts == null) return null;
  final year = int.parse(parts[1]!),
      month = int.parse(parts[2]!),
      day = int.parse(parts[3]!);
  final date = DateTime.utc(year, month, day);
  if (year == 0 ||
      date.year != year ||
      date.month != month ||
      date.day != day) {
    return null;
  }
  return date;
}

// Only accepts the already projected page. Both representations share it.
Widget? _customRecords(_RecordView view, Map props) {
  const icons = {
    'note': Icons.notes,
    'person': Icons.person_outline,
    'event': Icons.event,
    'place': Icons.place_outlined,
    'task': Icons.task_alt,
  };
  final title = view.title;
  final icon = icons[props['icon']];
  final companion = props['companion'];
  final format = props['format'] ?? 'plain';
  if (title == null ||
      (props['icon'] != null && icon == null) ||
      !const {'plain', 'uppercase', 'lowercase'}.contains(format) ||
      companion != null &&
          !const {'table', 'list', 'cards'}.contains(companion)) {
    return null;
  }
  for (final role in ['group', 'badge']) {
    if (props[role] != null && !view.names.contains(props[role])) return null;
  }
  if (view.rows.isEmpty) return view;
  final group = props['group'] == null
      ? null
      : view.names.indexOf(props['group']);
  final badge = props['badge'] == null
      ? null
      : view.names.indexOf(props['badge']);
  final groups = <String, List<List<String>>>{};
  for (final row in view.rows) {
    groups.putIfAbsent(group == null ? '' : row[group], () => []).add(row);
  }
  return Builder(
    builder: (context) {
      final theme = Theme.of(context);
      Widget tile(List<String> row) {
        final heading = switch (format) {
          'uppercase' => row[title].toUpperCase(),
          'lowercase' => row[title].toLowerCase(),
          _ => row[title],
        };
        return Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                Row(
                  children: [
                    if (icon != null) ...[
                      Icon(icon, color: theme.colorScheme.primary),
                      const SizedBox(width: 10),
                    ],
                    Expanded(
                      child: Text(heading, style: theme.textTheme.titleLarge),
                    ),
                  ],
                ),
                if (view.subtitle case final i?)
                  Text(row[i], style: theme.textTheme.bodyLarge),
                if (badge != null)
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: Container(
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(14),
                        color: theme.colorScheme.secondaryContainer,
                      ),
                      padding: const EdgeInsets.symmetric(
                        vertical: 4,
                        horizontal: 12,
                      ),
                      child: Text(
                        row[badge],
                        semanticsLabel: '${view.columns[badge]}: ${row[badge]}',
                        style: theme.textTheme.labelLarge?.copyWith(
                          color: theme.colorScheme.onSecondaryContainer,
                        ),
                      ),
                    ),
                  ),
                for (final (i, column) in view.columns.indexed)
                  if (!{title, view.subtitle, group, badge}.contains(i))
                    Text('$column · ${row[i]}'),
              ],
            ),
          ),
        );
      }

      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          for (final section in groups.entries) ...[
            if (group != null)
              Semantics(
                container: true,
                headingLevel: 3,
                child: Text(
                  '${view.columns[group]} · ${section.key} (${section.value.length})',
                  style: theme.textTheme.titleMedium,
                ),
              ),
            for (final row in section.value) tile(row),
          ],
          if (companion != null) ...[
            const Divider(),
            Text('Same page · $companion', style: theme.textTheme.labelLarge),
            _RecordView(
              companion,
              view.columns,
              view.rows,
              view.title,
              view.subtitle,
              null,
              null,
              view.names,
              paged: view.paged,
            ),
          ],
        ],
      );
    },
  );
}
