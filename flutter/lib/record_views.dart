part of 'controls.dart';

// Rendering starts after projection. Never use the input rows again, even
// for accessibility text, labels, identity or local selection.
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

// Compute sums exactly in decimal from the display strings. Integer inputs
// can exceed JavaScript's safe integer range, even for a single record.
class _Total {
  BigInt _sum = BigInt.zero;
  int _places = 0;

  double? add(String value) {
    if (value.length > 32) return null;
    final match = RegExp(
      r'^(-?)([0-9]+)(?:\.([0-9]+))?(?:[eE]([+-]?[0-9]{1,3}))?$',
    ).firstMatch(value);
    final amount = double.tryParse(value);
    if (match == null || amount == null || !amount.isFinite) return null;
    final fraction = match[3] ?? '';
    final places = fraction.length - int.parse(match[4] ?? '0');
    final digits = BigInt.parse('${match[1]}${match[2]}$fraction');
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
    return Semantics(
      container: true,
      excludeSemantics: true,
      label: '$name, ${view.columns[metric!]}, $display',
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

  @override
  void didUpdateWidget(_SelectedRecords oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Position is valid only within an identical page and mapping. There
    // is no durable row identity in this contract.
    final a = oldWidget.view, b = widget.view;
    if (a.kind != b.kind ||
        a.title != b.title ||
        a.time != b.time ||
        !listEquals(a.names, b.names) ||
        a.rows.length != b.rows.length ||
        a.rows.indexed.any((row) => !listEquals(row.$2, b.rows[row.$1]))) {
      selected = null;
      page = Object();
    }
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
        DropdownButton<int>(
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
          onChanged: (index) => setState(() => selected = index),
        ),
        if (selected case final i?) ...[
          widget.entry(rows[i]),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton(
              onPressed: () => setState(() => selected = null),
              child: const Text('Clear selection'),
            ),
          ),
        ],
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
            ),
          ],
        ],
      );
    },
  );
}
