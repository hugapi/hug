import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const hint = 'Set a positive duration to enable the alert.';
const duration = {
  'kind': 'int',
  'name': 'entry.length',
  'label': 'Length',
  'duration_unit': 'minutes',
  'default': 0,
  'hint': 'At most 120 minutes.',
};
const alarm = {
  'kind': 'bool',
  'name': 'entry.alarm',
  'label': 'Alert',
  'default': false,
  'available_if': {'op': 'positive', 'field': 'entry.length', 'message': hint},
};

Widget app(
  List<Map<String, dynamic>> fields,
  List<Map<String, dynamic>> sent, {
  bool inert = false,
  bool reject = false,
  String rejection = 'The alert needs time.',
  List<String> clear = const [],
}) => MaterialApp(
  theme: hugTheme(Brightness.light),
  home: Scaffold(
    body: SingleChildScrollView(
      padding: const EdgeInsets.all(12),
      child: HugForm(
        inert: inert,
        form: {
          'id': 'session',
          'title': 'Activity',
          'button': 'Save',
          'fields': fields,
          'clear_on_success': clear,
        },
        submit: (message) async {
          sent.add(message);
          if (reject) {
            return {
              'errors': {'entry.alarm': rejection},
            };
          }
          return {'result': 'Saved'};
        },
      ),
    ),
  ),
);

void main() {
  Finder chooser() => find.bySemanticsLabel('Choose duration for Length');
  CheckboxListTile toggle(WidgetTester tester) =>
      tester.widget(find.byType(CheckboxListTile).last);
  testWidgets(
    'Guidance follows dotted input while preserving true until edited',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      await tester.pumpWidget(app([alarm, duration], sent, reject: true));
      expect(toggle(tester).onChanged, isNull);
      expect(find.text(hint), findsOneWidget);
      for (final bad in ['-1', 'x', '0', '', '+0', '9223372036854775808']) {
        await tester.enterText(find.byType(TextField), bad);
        await tester.pump();
        expect(toggle(tester).onChanged, isNull, reason: bad);
      }
      await tester.enterText(find.byType(TextField), '+0015');
      await tester.pump();
      expect(toggle(tester).onChanged, isNotNull);
      await tester.tap(find.text('Alert'));
      await tester.pumpAndSettle();
      expect(toggle(tester).value, isTrue);
      await tester.enterText(find.byType(TextField), '0');
      await tester.pumpAndSettle();
      expect(toggle(tester).value, isTrue);
      expect(toggle(tester).onChanged, isNotNull);
      expect(find.text(hint), findsOneWidget);
      expect(sent, isEmpty);
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(sent.single, {'entry.length': '0', 'entry.alarm': true});
      expect(find.text('The alert needs time.'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '12');
      await tester.pumpAndSettle();
      expect(find.text('The alert needs time.'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '0');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Alert'));
      await tester.pumpAndSettle();
      expect(toggle(tester).value, isFalse);
      expect(toggle(tester).onChanged, isNull);
      expect(find.text(hint), findsOneWidget);
    },
  );

  testWidgets(
    'Correcting the source replaces the matching error with live guidance',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        app([duration, alarm], sent, reject: true, rejection: hint),
      );
      await tester.enterText(find.byType(TextField), '5');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Alert'));
      await tester.enterText(find.byType(TextField), '0');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(toggle(tester).focusNode!.hasFocus, isTrue);
      await tester.enterText(find.byType(TextField), '1');
      await tester.pumpAndSettle();
      expect(find.text(hint), findsNothing);
      expect(toggle(tester).value, isTrue);
      await tester.enterText(find.byType(TextField), '0');
      await tester.pumpAndSettle();
      expect(find.text(hint), findsOneWidget);
      toggle(tester).focusNode!.requestFocus();
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await tester.pumpAndSettle();
      expect(toggle(tester).value, isFalse);
      expect(
        tester.widget<TextField>(find.byType(TextField)).focusNode!.hasFocus,
        isTrue,
      );
      expect(sent, hasLength(1));
    },
  );

  testWidgets('Unknown sources and unsupported operators defer to the server', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    await tester.pumpWidget(app([alarm], sent));
    expect(toggle(tester).onChanged, isNotNull);
    await tester.pumpWidget(
      app([
        duration,
        {
          ...alarm,
          'available_if': {
            'op': 'opaque',
            'field': 'entry.length',
            'message': hint,
          },
        },
      ], sent),
    );
    expect(toggle(tester).onChanged, isNotNull);
    expect(sent, isEmpty);
  });

  testWidgets('Minutes picker updates on Apply and the form drives reset', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final sent = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      app([duration, alarm], sent, clear: ['entry.length', 'entry.alarm']),
    );
    await tester.tap(chooser());
    await tester.pumpAndSettle();
    expect(find.byType(TextFormField), findsNWidgets(2));
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
    await tester.enterText(find.byType(TextFormField).first, '1');
    // An unrelated host rebuild must not discard an uncommitted picker draft.
    await tester.pumpWidget(
      app([duration, alarm], sent, clear: ['entry.length', 'entry.alarm']),
    );
    await tester.enterText(find.byType(TextFormField).last, '60');
    await tester.pumpAndSettle();
    expect(find.text('Use 0 to 59.'), findsOneWidget);
    expect(
      tester.widget<OutlinedButton>(find.byType(OutlinedButton)).onPressed,
      isNull,
    );
    await tester.enterText(find.byType(TextFormField).last, '5');
    await tester.pumpAndSettle();
    expect(find.text('65 minutes'), findsOneWidget);
    await tester.tap(find.text('Apply duration'));
    await tester.pumpAndSettle();
    expect(find.text('65'), findsOneWidget);
    expect(find.textContaining('At most 120 minutes.'), findsOneWidget);
    expect(sent, isEmpty);
    await tester.tap(find.text('Alert'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.single, {'entry.length': '65', 'entry.alarm': true});
    expect(find.text('0'), findsOneWidget);
    expect(toggle(tester).onChanged, isNull);
  });

  testWidgets(
    'Seconds picker handles intervals over a day, overflow and cancellation',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        app([
          {...duration, 'duration_unit': 'seconds', 'default': 90061},
        ], sent),
      );
      await tester.tap(chooser());
      await tester.pumpAndSettle();
      expect(find.text('25'), findsOneWidget);
      expect(find.text('1'), findsNWidgets(2));
      await tester.enterText(
        find.byType(TextFormField).first,
        '9223372036854775807',
      );
      await tester.pumpAndSettle();
      expect(find.text('Duration is too large.'), findsOneWidget);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(find.text('90061'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '1x2');
      await tester.tap(chooser());
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('1x2'), findsOneWidget);
      expect(sent, isEmpty);
      await tester.enterText(find.byType(TextField), '9223372036854775807');
      await tester.tap(chooser());
      await tester.pumpAndSettle();
      expect(find.text('9223372036854775807 seconds'), findsOneWidget);
      await tester.tap(find.text('Apply duration'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(sent.single, {'entry.length': '9223372036854775807'});
    },
  );

  testWidgets('Inert and nullable controls never activate a hidden duration', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    final fields = [
      {...duration, 'nullable': true, 'default': 2},
      alarm,
    ];
    await tester.pumpWidget(app(fields, sent, inert: true));
    expect(
      tester.widget<IconButton>(find.byType(IconButton)).onPressed,
      isNull,
    );
    expect(toggle(tester).onChanged, isNull);
    await tester.pumpWidget(app(fields, sent));
    await tester.tap(find.text('Use null for Length'));
    await tester.pumpAndSettle();
    expect(
      tester.widget<IconButton>(find.byType(IconButton)).onPressed,
      isNull,
    );
    expect(toggle(tester).onChanged, isNull);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.single, {'entry.length': null, 'entry.alarm': false});
  });
}
