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

/// One foreground timer for the visible projection, never one per cell.
/// Recompute from real instants after a pause rather than counting callbacks.
class _RecordClock extends StatefulWidget {
  const _RecordClock(this.view, this.field, this.mode, this.now);
  final _RecordView view;
  final int field;
  final String mode;
  final DateTime Function()? now;

  @override
  State<_RecordClock> createState() => _RecordClockState();
}

class _RecordClockState extends State<_RecordClock> {
  Timer? _timer;
  late final AppLifecycleListener _lifecycle;
  late List<DateTime?> _stamps;
  late DateTime _now;
  bool _visible = false;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onStateChange: (_) => setState(_sync));
    _parse();
  }

  void _parse() {
    _stamps = [for (final row in widget.view.rows) _instant(row[widget.field])];
    _now = (widget.now ?? DateTime.now)();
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
        !_stamps.any((s) => s != null)) {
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
        if (_stamps[i] case final instant?)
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
    );
  }
}
