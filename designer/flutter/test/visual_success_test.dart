import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_success.dart';
import 'package:material_ui/material_ui.dart';

const action = <String, dynamic>{
  'id': 'file.py:create',
  'fields': [
    {
      'name': 'entry.title',
      'label': 'What happened?',
      'default': 'private example',
    },
    {'name': 'entry.author', 'label': 'Your name'},
    {'name': '_actor', 'label': 'Hidden identity'},
    {'name': 'entry._private', 'label': 'Hidden value'},
  ],
};

class Setup {
  Setup({this.options = const {}, this.form = action});
  Data options, form;
  final log = <Data>[];
  Future<void> show(WidgetTester t, {double scale = 1}) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(266, 730);
    addTearDown(t.view.resetDevicePixelRatio);
    addTearDown(t.view.resetPhysicalSize);
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: MediaQueryData(textScaler: TextScaler.linear(scale)),
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(14),
              child: StatefulBuilder(
                builder: (_, update) => VisualSuccess(
                  form: form,
                  options: options,
                  onChange: (change) => update(() {
                    log.add(change);
                    options = change;
                  }),
                ),
              ),
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
  }
}

Future<void> tap(WidgetTester t, Finder target) async {
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

Future<void> open(WidgetTester t) => tap(t, find.text('Form behavior'));

void main() {
  testWidgets(
    'Clear and focus only explicit public inputs, retaining unrelated keys',
    (t) async {
      const extra = {
        'future': {'value': true},
      };
      final draft = Setup(options: extra);
      await draft.show(t);
      await open(t);
      expect(draft.log, isEmpty);
      expect(find.textContaining('Hidden'), findsNothing);
      expect(find.textContaining('private example'), findsNothing);
      await tap(t, find.text('Clear entry.title'));
      expect(draft.options, {
        ...extra,
        'clear_on_success': ['entry.title'],
      });
      await tap(t, find.text('Focus after success'));
      expect(find.text('_actor'), findsNothing);
      expect(find.text('entry._private'), findsNothing);
      await tap(t, find.text('entry.author').last);
      await t.enterText(find.byType(TextField).first, 'Save this entry?');
      await t.pumpAndSettle();
      expect(draft.options, {
        ...extra,
        'clear_on_success': ['entry.title'],
        'focus_on_success': 'entry.author',
        'confirmation': 'Save this entry?',
      });
      await tap(t, find.byTooltip('Reset focus'));
      expect(draft.options.containsKey('focus_on_success'), isFalse);
      expect(find.text('Unchanged'), findsOneWidget);
      await tap(t, find.byTooltip('Reset fields to clear'));
      expect(draft.options, {...extra, 'confirmation': 'Save this entry?'});
      await tap(t, find.byTooltip('Reset confirmation'));
      expect(draft.options, extra);
      expect(find.text('Save this entry?'), findsNothing);
      expect(draft.log.first, {
        ...extra,
        'clear_on_success': ['entry.title'],
      });
    },
  );

  testWidgets(
    'A stale selection is disclosed without displaying it or silently retargeting',
    (t) async {
      const stale = {
        'clear_on_success': ['entry.title', 'entry.removed'],
        'focus_on_success': '_actor',
        'other': 11,
      };
      final draft = Setup(options: stale);
      await draft.show(t);
      expect(find.textContaining('Check unavailable'), findsOneWidget);
      await open(t);
      expect(find.textContaining('removed'), findsNothing);
      expect(find.textContaining('_actor'), findsNothing);
      expect(draft.log, isEmpty);
      await tap(t, find.byTooltip('Reset focus'));
      expect(draft.options['clear_on_success'], stale['clear_on_success']);
      await tap(t, find.byTooltip('Reset fields to clear'));
      expect(draft.options, {'other': 11});
      expect(find.text('Clear entry.title'), findsOneWidget);
    },
  );

  testWidgets(
    'External undo and switching forms refresh the message without emitting an edit',
    (t) async {
      final draft = Setup(options: {'confirmation': 'Continue?'});
      await draft.show(t);
      await open(t);
      expect(find.text('Continue?'), findsOneWidget);
      draft.options = {'confirmation': 'Proceed?'};
      await draft.show(t);
      expect(find.text('Proceed?'), findsOneWidget);
      draft.form = {'id': 'file.py:ping', 'fields': []};
      draft.options = {};
      await draft.show(t);
      await open(t);
      expect(find.text('Proceed?'), findsNothing);
      expect(find.textContaining('no public inputs'), findsOneWidget);
      expect(draft.log, isEmpty);
      await t.enterText(find.byType(TextField).first, 'Continue?');
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField).first, '');
      await t.pumpAndSettle();
      expect(draft.options, isEmpty);
    },
  );

  testWidgets(
    'Space edits only the focused checkbox and large labels fit a narrow inspector',
    (t) async {
      final draft = Setup();
      await draft.show(t, scale: 2);
      await open(t);
      final control = find.text('Clear entry.author');
      await t.ensureVisible(control);
      await t.pumpAndSettle();
      Focus.of(t.element(control)).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.space);
      await t.pumpAndSettle();
      expect(draft.options, {
        'clear_on_success': ['entry.author'],
      });
      await tap(t, control);
      expect(draft.options, isEmpty);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Confirmation stays literal and warns on blank or oversized prompts',
    (t) async {
      final draft = Setup(options: {'other': 5});
      await draft.show(t);
      await open(t);
      final input = find.byType(TextField).first;
      await t.enterText(input, ' ');
      await t.pumpAndSettle();
      expect(find.text('Enter a message or clear it.'), findsOneWidget);
      await t.enterText(input, 'Check\u200b?');
      await t.pumpAndSettle();
      expect(find.text('Use plain text on one line.'), findsOneWidget);
      await t.enterText(input, '💡' * 257);
      await t.pumpAndSettle();
      expect(find.text('Use 256 characters or fewer.'), findsOneWidget);
      final exact = '💡' * 256;
      await t.enterText(input, exact);
      await t.pumpAndSettle();
      expect(find.text('Use 256 characters or fewer.'), findsNothing);
      expect(draft.options, {'other': 5, 'confirmation': exact});
    },
  );
}
