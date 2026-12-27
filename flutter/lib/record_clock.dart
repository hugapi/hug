part of 'controls.dart';

// A date or wall time is not an instant. Never apply the device zone implicitly.
// Validate the day before parsing as Dart otherwise normalizes e.g. February 31.
DateTime? _instant(String stamp) {
  if (_day(stamp) == null) return null;
  final value = DateTime.tryParse(stamp);
  return value != null && value.isUtc ? value : null;
}

String _interval(Duration delta) {
  if (delta.inDays > 0) {
    final hours = delta.inHours % 24;
    return '${delta.inDays} d${hours == 0 ? '' : ' $hours hr'}';
  }
  if (delta.inHours > 0) {
    final minutes = delta.inMinutes % 60;
    return '${delta.inHours} hr${minutes == 0 ? '' : ' $minutes min'}';
  }
  return delta.inMinutes == 0 ? 'under 1 min' : '${delta.inMinutes} min';
}

String _clockText(DateTime stamp, DateTime now, String mode) {
  final difference = stamp.difference(now);
  final later = difference > Duration.zero;
  final span = _interval(difference.abs());
  return switch (mode) {
    'elapsed' => later ? 'Starts in $span' : '$span elapsed',
    'upcoming' =>
      later
          ? 'Due in $span'
          : difference.inMinutes == 0
          ? 'Due now'
          : '$span overdue',
    _ =>
      later
          ? 'in $span'
          : difference.inMinutes == 0
          ? 'just now'
          : '$span ago',
  };
}

// Web DateTime has millisecond precision. Preserve Python's remaining
// microseconds when comparing two stored instants near a minute boundary.
int _subMillis(String value) {
  final fraction = RegExp(r'\.([0-9]{4,6})').firstMatch(value)?[1];
  return fraction == null
      ? 0
      : int.parse(fraction.padRight(6, '0').substring(3));
}

String _completed(String start, String end) {
  final from = _instant(start);
  final to = _instant(end);
  if (from == null || to == null) return 'Check timestamps and offsets';
  final delta = Duration(
    milliseconds: to.millisecondsSinceEpoch - from.millisecondsSinceEpoch,
    microseconds: _subMillis(end) - _subMillis(start),
  );
  if (delta.isNegative) return 'End before start';
  if (delta == Duration.zero) return '0 sec total';
  if (delta.inSeconds == 0) return 'under 1 sec total';
  if (delta.inMinutes == 0) return '${delta.inSeconds} sec total';
  return '${_interval(delta)} total';
}

/// One foreground timer for the visible projection, never one per cell.
/// Recompute from real instants after a pause rather than counting callbacks.
class _RecordClock extends StatefulWidget {
  const _RecordClock(this.view, this.field, this.mode, this.now, {this.end});
  final _RecordView view;
  final int field;
  final int? end;
  final String mode;
  final DateTime Function()? now;

  @override
  State<_RecordClock> createState() => _RecordClockState();
}

class _RecordClockState extends State<_RecordClock> {
  Timer? _timer;
  late final AppLifecycleListener _lifecycle;
  late List<({DateTime? running, String? settled})> _stamps;
  late DateTime _now;
  bool _visible = false;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onStateChange: (_) => setState(_sync));
    _parse();
  }

  void _parse() {
    final end = widget.end;
    _stamps = [
      for (final row in widget.view.rows)
        if (end != null && row[end] != '—')
          (running: null, settled: _completed(row[widget.field], row[end]))
        else
          (running: _instant(row[widget.field]), settled: null),
    ];
    if (_stamps.any((s) => s.running != null)) {
      _now = (widget.now ?? DateTime.now)();
    }
  }

  @override
  void didUpdateWidget(_RecordClock oldWidget) {
    super.didUpdateWidget(oldWidget);
    _parse();
    _sync();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _visible = TickerMode.valuesOf(context).enabled;
    _sync();
  }

  void _sync() {
    final state = WidgetsBinding.instance.lifecycleState;
    if (!_visible ||
        state != AppLifecycleState.resumed ||
        !_stamps.any((s) => s.running != null)) {
      _timer?.cancel();
      _timer = null;
      return;
    }
    if (_timer != null) return;
    _now = (widget.now ?? DateTime.now)();
    _timer = Timer.periodic(const Duration(minutes: 1), (_) {
      setState(() => _now = (widget.now ?? DateTime.now)());
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _lifecycle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final view = widget.view;
    final rows = [
      for (final (i, row) in view.rows.indexed)
        if (_stamps[i].settled case final label?)
          (List<String>.of(row)
            ..[widget.field] = '${row[widget.field]} · $label')
        else if (_stamps[i].running case final instant?)
          (List<String>.of(row)
            ..[widget.field] =
                '${row[widget.field]} · ${_clockText(instant, _now, widget.mode)}')
        else
          row,
    ];
    return _RecordView(
      view.kind,
      view.columns,
      rows,
      view.title,
      view.subtitle,
      view.time,
      view.metric,
      view.names,
      paged: view.paged,
    );
  }
}
