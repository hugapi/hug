part of 'main.dart';

const _localFormats = {
  'date': 'YYYY-MM-DD',
  'time': 'HH:MM or HH:MM:SS.sss',
  'datetime': 'YYYY-MM-DDTHH:MM or YYYY-MM-DDTHH:MM:SS.sss',
};
final _localClock = RegExp(
  r'^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d{1,3})?)?$',
);

String _two(int n) => n.toString().padLeft(2, '0');
String _calendar(DateTime day) =>
    "${day.year.toString().padLeft(4, '0')}-${_two(day.month)}-${_two(day.day)}";

// Check the calendar separately from the clock. Constructing a local
// timestamp here would silently normalize nonexistent times during DST.
bool _validDay(String text) {
  if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text)) return false;
  final day = DateTime.tryParse('${text}T00:00Z');
  return day != null && day.year > 0 && _calendar(day) == text;
}

bool _validLocal(String type, String value) {
  if (type == 'date') return _validDay(value);
  if (type == 'time') return _localClock.hasMatch(value);
  final parts = value.split('T');
  return parts.length == 2 &&
      _validDay(parts.first) &&
      _localClock.hasMatch(parts.last);
}

class _LocalField extends StatefulWidget {
  const _LocalField({
    super.key,
    required this.type,
    required this.label,
    required this.hint,
    required this.optional,
    required this.locked,
    required this.validate,
    required this.save,
  });
  final String type, label;
  final String? hint;
  final bool optional, locked;
  final FormFieldValidator<String> validate;
  final FormFieldSetter<String> save;

  @override
  State<_LocalField> createState() => _LocalFieldState();
}

class _LocalFieldState extends State<_LocalField> {
  final controller = TextEditingController();
  final focus = FocusNode();

  @override
  void dispose() {
    controller.dispose();
    focus.dispose();
    super.dispose();
  }

  Future<void> pick() async {
    final original = controller.text;
    final parts = original.split('T');
    final type = widget.type;
    final now = DateTime.now();
    String value = '';
    if (type != 'time') {
      final day = await showDatePicker(
        context: context,
        initialDate: _validDay(parts.first) ? DateTime.parse(parts.first) : now,
        firstDate: DateTime(1),
        lastDate: DateTime(9999, 12, 31),
      );
      if (day == null || !mounted || widget.locked) return;
      value = _calendar(day);
    }
    if (type != 'date') {
      final match = _localClock.firstMatch(parts.last);
      final initial = match == null
          ? TimeOfDay.fromDateTime(now)
          : TimeOfDay(hour: int.parse(match[1]!), minute: int.parse(match[2]!));
      final answer = await showTimePicker(
        context: context,
        initialTime: initial,
      );
      if (answer == null || !mounted || widget.locked) return;
      if (type == 'datetime') value += 'T';
      // The picker can only edit hours and minutes. Retain typed precision
      // when confirming the same time or changing just the date.
      value += match != null && answer == initial
          ? parts.last
          : '${_two(answer.hour)}:${_two(answer.minute)}';
    }
    if (controller.text != original || widget.type != type) return;
    controller.value = TextEditingValue(
      text: value,
      selection: TextSelection.collapsed(offset: value.length),
    );
    focus.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final prompt = 'Choose ${widget.label}';
    return TextFormField(
      controller: controller,
      focusNode: focus,
      autocorrect: false,
      enableSuggestions: false,
      validator: widget.validate,
      onSaved: widget.save,
      autovalidateMode: AutovalidateMode.onUserInteractionIfError,
      inputFormatters: [
        TextInputFormatter.withFunction(
          (old, next) => widget.locked ? old : next,
        ),
      ],
      decoration: InputDecoration(
        border: const OutlineInputBorder(),
        labelText: widget.label,
        hintText: _localFormats[widget.type],
        helperText: [
          if (widget.hint != null) widget.hint,
          if (widget.type != 'date') 'Local time, without a time zone.',
          if (widget.optional) 'Leave blank for the Python default.',
        ].join(' '),
        helperMaxLines: 6,
        errorMaxLines: 6,
        suffixIcon: Tooltip(
          message: prompt,
          excludeFromSemantics: true,
          child: IconButton(
            icon: Icon(
              widget.type == 'time' ? Icons.schedule : Icons.calendar_today,
              semanticLabel: prompt,
            ),
            onPressed: widget.locked ? null : pick,
          ),
        ),
      ),
    );
  }
}
