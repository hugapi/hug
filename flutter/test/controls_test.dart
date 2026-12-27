import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const shipping = {
  'id': 'shipping',
  'title': 'Shipping',
  'description': 'Estimate the postage.',
  'button': 'Get quote',
  'fields': [
    {
      'name': 'weight',
      'label': 'Weight',
      'kind': 'float',
      'required': true,
      'hint': 'Use kilograms.',
    },
    {'name': 'count', 'label': 'Count', 'kind': 'int', 'default': 1},
    {
      'name': 'international',
      'label': 'International',
      'kind': 'bool',
      'default': false,
    },
    {
      'name': 'speed',
      'label': 'Speed',
      'kind': 'choice',
      'choices': ['Standard', 'Express'],
      'default': 'Standard',
    },
  ],
};

const board = {
  'id': 'compose',
  'title': 'Compose',
  'button': 'Post',
  'fields': [
    {'name': 'email', 'label': 'Email', 'kind': 'str'},
    {'name': 'text', 'label': 'Message', 'kind': 'str', 'required': true},
  ],
  'clear_on_success': ['text'],
  'focus_on_success': 'text',
};

Widget host(List<Widget> forms) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(children: forms),
    ),
  ),
);

void main() {
  testWidgets('Only an inert preview can wrap the submit action', (t) async {
    for (final inert in [true, false]) {
      await t.pumpWidget(
        host([
          HugForm(
            key: ValueKey(inert),
            form: shipping,
            inert: inert,
            actionBuilder: (child) =>
                KeyedSubtree(key: const Key('inspected'), child: child),
            submit: (_) => fail('unexpected submission'),
          ),
        ]),
      );
      await t.pumpAndSettle();
      expect(
        find.byKey(const Key('inspected')),
        inert ? findsOneWidget : findsNothing,
      );
      expect(
        t.widget<FilledButton>(find.byType(FilledButton)).onPressed == null,
        inert,
      );
    }
  });

  testWidgets('An inert choice announces the selected value without a tap', (
    t,
  ) async {
    await t.pumpWidget(
      host([
        HugForm(form: shipping, inert: true, submit: (_) => fail('inert')),
      ]),
    );
    await t.pumpAndSettle();
    final speed = find.bySemanticsLabel('Speed');
    expect(speed, findsOneWidget);
    expect(
      t.getSemantics(speed),
      isSemantics(
        isButton: true,
        hasEnabledState: true,
        isEnabled: false,
        hasTapAction: false,
        value: 'Standard',
      ),
    );
  });

  testWidgets('A literal Not set, empty, omitted and null remain distinct', (
    t,
  ) async {
    final calls = <Map<String, dynamic>>[];
    await t.pumpWidget(
      host([
        HugForm(
          form: const {
            'id': 'pick',
            'title': 'Pick',
            'button': 'Send',
            'fields': [
              {
                'name': 'mode',
                'label': 'Mode',
                'kind': 'choice',
                'required': true,
                'nullable': true,
                'choices': ['Not set', '', 'Not set 2'],
              },
            ],
          },
          submit: (values) async {
            calls.add(values);
            return {'result': 'Recorded'};
          },
        ),
      ]),
    );
    Future<void> send([String? choice]) async {
      if (choice != null) {
        await t.tap(find.byType(DropdownButton<String>));
        await t.pumpAndSettle();
        await t.tap(find.text(choice).last);
        await t.pumpAndSettle();
      }
      await t.tap(find.text('Send'));
      await t.pumpAndSettle();
    }

    await send();
    await send('Not set 3');
    await send('Not set');
    await send('(empty)');
    await send('Not set 3');
    expect(calls, [
      {},
      {'mode': null},
      {'mode': 'Not set'},
      {'mode': ''},
      {'mode': null},
    ]);
  });

  final inputs = find.byType(TextField);
  TextField field(WidgetTester tester, int i) =>
      tester.widget<TextField>(inputs.at(i));

  testWidgets('numeric reset restores zero and repeats with a fresh note', (
    tester,
  ) async {
    final requests = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      host([
        HugForm(
          form: const {
            'id': 'log',
            'title': 'Record activity',
            'button': 'Save',
            'fields': [
              {
                'kind': 'int',
                'name': 'minutes',
                'default': 0,
                'nullable': true,
              },
              {'kind': 'str', 'name': 'note', 'default': ''},
            ],
            'clear_on_success': ['note', 'minutes'],
          },
          submit: (values) async {
            requests.add(values);
            return {'result': 'Saved'};
          },
        ),
      ]),
    );
    await tester.enterText(inputs.first, '15');
    await tester.enterText(inputs.last, 'Saw');
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text('Use null for minutes'));
    await tester.pumpAndSettle();
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
    }
    expect(requests, [
      {'minutes': '15', 'note': 'Saw'},
      {'minutes': '0', 'note': ''},
      {'minutes': null, 'note': ''},
      {'minutes': '0', 'note': ''},
    ]);
  });

  testWidgets(
    'time picker keeps seconds and a cancelled date keeps its draft',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(375, 812);
      addTearDown(tester.view.reset);
      final saved = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        host([
          HugForm(
            form: const {
              'id': 'event',
              'title': 'Activity',
              'button': 'Save',
              'fields': [
                {
                  'kind': 'date',
                  'name': 'day',
                  'label': 'Day',
                  'default': '2028-02-29',
                },
                {
                  'kind': 'time',
                  'name': 'at',
                  'label': 'At',
                  'default': '09:30:05.125',
                },
                {
                  'kind': 'datetime',
                  'name': 'start',
                  'label': 'Start',
                  'default': '2028-02-29T00:00',
                },
              ],
            },
            submit: (values) async {
              saved.add(values);
              return {'result': 'Saved'};
            },
          ),
        ]),
      );
      Future<void> tap(Finder finder) async {
        await tester.tap(finder);
        await tester.pumpAndSettle();
      }

      await tap(find.bySemanticsLabel('Choose Day'));
      await tap(find.text('Cancel'));
      await tap(find.bySemanticsLabel('Choose At'));
      await tap(find.text('OK'));
      await tap(find.bySemanticsLabel('Choose Start'));
      await tap(find.text('OK'));
      await tap(find.text('OK'));
      expect(saved, isEmpty);
      await tap(find.text('Save'));
      expect(saved.single, {
        'day': '2028-02-29',
        'at': '09:30:05.125',
        'start': '2028-02-29T00:00',
      });
    },
  );

  testWidgets('nullable notes preserve empty text, drafts and error focus', (
    tester,
  ) async {
    final requests = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      host([
        HugForm(
          form: const {
            'id': 'notes',
            'title': 'Notes',
            'button': 'Save',
            'focus_on_success': 'notes',
            'fields': [
              {
                'kind': 'str',
                'name': 'notes',
                'label': 'Notes',
                'nullable': true,
                'required': false,
                'default': null,
              },
            ],
          },
          submit: (values) async {
            requests.add(values);
            if (requests.length == 1) {
              return {
                'errors': {'notes': 'Please supply notes.'},
              };
            }
            return {'result': 'Saved'};
          },
        ),
      ]),
    );
    final checkbox = find.byType(CheckboxListTile);
    CheckboxListTile toggle() => tester.widget<CheckboxListTile>(checkbox);
    Future<void> tap(String label) async {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    expect(toggle().value, isTrue);
    expect(field(tester, 0).enabled, isFalse);
    await tap('Save');
    expect(requests.single, {'notes': null});
    expect(toggle().focusNode!.hasFocus, isTrue);
    expect(find.text('Please supply notes.'), findsOneWidget);
    await tap('Use null for Notes');
    expect(field(tester, 0).enabled, isTrue);
    expect(find.text('Please supply notes.'), findsNothing);
    await tap('Save');
    expect(requests.last, {'notes': ''});
    expect(field(tester, 0).focusNode!.hasFocus, isTrue);
    await tester.enterText(inputs, 'Keep this draft');
    await tap('Use null for Notes');
    await tap('Save');
    expect(requests.last, {'notes': null});
    expect(toggle().focusNode!.hasFocus, isTrue);
    await tap('Use null for Notes');
    expect(field(tester, 0).controller!.text, 'Keep this draft');
    await tap('Save');
    expect(requests.last, {'notes': 'Keep this draft'});
    expect(requests, hasLength(4));
  });

  testWidgets(
    'required numeric, false and choice defaults are distinct from null',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final requests = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        host([
          HugForm(
            form: const {
              'id': 'options',
              'title': 'Options',
              'button': 'Apply',
              'fields': [
                {
                  'kind': 'int',
                  'label': 'Count',
                  'name': 'count',
                  'nullable': true,
                  'required': true,
                },
                {
                  'kind': 'bool',
                  'label': 'Urgent',
                  'name': 'urgent',
                  'nullable': true,
                  'default': false,
                },
                {
                  'kind': 'choice',
                  'label': 'Mode',
                  'name': 'mode',
                  'nullable': true,
                  'default': 'Express',
                  'choices': ['Standard', 'Express'],
                },
              ],
            },
            submit: (values) async {
              requests.add(values);
              return {'result': 'Applied'};
            },
          ),
        ]),
      );
      final toggles = find.byType(CheckboxListTile);
      expect(
        tester
            .widgetList<CheckboxListTile>(toggles)
            .every((t) => t.value == false),
        isTrue,
      );
      expect(field(tester, 0).enabled, isTrue);
      await tester.enterText(inputs, '0');
      Future<void> apply() async {
        await tester.tap(find.text('Apply'));
        await tester.pumpAndSettle();
      }

      Future<void> toggleAll() async {
        for (final label in ['Count', 'Urgent']) {
          await tester.tap(find.text('Use null for $label'));
          await tester.pumpAndSettle();
        }
      }

      await apply();
      expect(requests.single, {
        'count': '0',
        'urgent': false,
        'mode': 'Express',
      });
      await toggleAll();
      expect(field(tester, 0).enabled, isFalse);
      expect(tester.widget<CheckboxListTile>(toggles.at(1)).onChanged, isNull);
      Future<void> choose(String label) async {
        await tester.tap(find.byType(DropdownButton<String>));
        await tester.pumpAndSettle();
        await tester.tap(find.text(label).last);
        await tester.pumpAndSettle();
      }

      await choose('Not set');
      await apply();
      expect(requests.last, {'count': null, 'urgent': null, 'mode': null});
      await toggleAll();
      await choose('Express');
      await apply();
      expect(requests.last, requests.first);
    },
  );

  testWidgets('keyboard traverses a narrow form before explicit submission', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final requests = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      host([
        HugForm(
          form: shipping,
          submit: (values) async {
            requests.add(values);
            return {'result': '45.0'};
          },
        ),
      ]),
    );
    Future<void> press(LogicalKeyboardKey key) async {
      await tester.sendKeyEvent(key);
      await tester.pumpAndSettle();
    }

    await tester.enterText(inputs.first, '10');
    await press(LogicalKeyboardKey.tab);
    expect(field(tester, 1).focusNode!.hasFocus, isTrue);
    await press(LogicalKeyboardKey.tab);
    await press(LogicalKeyboardKey.space);
    await press(LogicalKeyboardKey.tab);
    await press(LogicalKeyboardKey.tab);
    expect(requests, isEmpty);
    expect(find.bySemanticsLabel('Get quote'), findsOneWidget);
    await press(LogicalKeyboardKey.enter);
    expect(requests.single['international'], isTrue);
    expect(find.text('45.0'), findsOneWidget);
  });

  testWidgets('send only on explicit submit and preserve raw numeric values', (
    tester,
  ) async {
    final requests = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      host([
        HugForm(
          form: shipping,
          submit: (values) async {
            requests.add(values);
            if (values['weight'] == '1,25') {
              return {
                'errors': {'weight': 'Use a decimal point.'},
              };
            }
            return {'result': '45.0'};
          },
        ),
      ]),
    );
    expect(find.text('Use kilograms.'), findsOneWidget);
    expect(field(tester, 0).keyboardType.decimal, isTrue);
    expect(field(tester, 1).keyboardType.decimal, isFalse);
    await tester.enterText(inputs.first, '1,25');
    await tester.tap(find.text('International'));
    await tester.tap(find.text('Standard').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Express').last);
    await tester.pumpAndSettle();
    expect(requests, isEmpty);
    await tester.tap(find.text('Get quote'));
    await tester.pumpAndSettle();
    expect(requests.single, {
      'weight': '1,25',
      'count': '1',
      'international': true,
      'speed': 'Express',
    });
    expect(find.text('Use a decimal point.'), findsOneWidget);
    expect(field(tester, 0).focusNode!.hasFocus, isTrue);
    await tester.enterText(inputs.first, '10');
    await tester.tap(find.text('Get quote'));
    await tester.pumpAndSettle();
    expect(find.text('Use a decimal point.'), findsNothing);
    expect(find.text('45.0'), findsOneWidget);
  });

  testWidgets('success clears and focuses only the requested field', (
    tester,
  ) async {
    var calls = 0;
    await tester.pumpWidget(
      host([
        HugForm(
          form: board,
          submit: (values) async {
            calls++;
            if (calls == 1) return {'error': 'Try later.'};
            return {'result': 'Posted'};
          },
        ),
      ]),
    );
    await tester.enterText(inputs.first, 'ada@example.org');
    await tester.enterText(inputs.last, 'Draft');
    for (final ok in [false, true]) {
      await tester.tap(find.text('Post'));
      await tester.pumpAndSettle();
      expect(find.text(ok ? 'Posted' : 'Try later.'), findsOneWidget);
      expect(field(tester, 0).controller!.text, 'ada@example.org');
      expect(field(tester, 1).controller!.text, ok ? '' : 'Draft');
    }
    expect(field(tester, 1).focusNode!.hasFocus, isTrue);
  });

  testWidgets(
    'independent drafts survive resize and pending work cannot repeat',
    (tester) async {
      final reply = Completer<Map<String, dynamic>>();
      var calls = 0;
      await tester.pumpWidget(
        host([
          HugForm(
            form: board,
            submit: (values) {
              calls++;
              return reply.future;
            },
          ),
          HugForm(
            form: {...board, 'id': 'other', 'button': 'Reply'},
            submit: (values) async => {'result': 'Sent'},
          ),
        ]),
      );
      await tester.enterText(inputs.at(1), 'First');
      await tester.tap(find.text('Post'));
      await tester.pump();
      await tester.tap(find.text('Submitting…'));
      expect(calls, 1);
      await tester.enterText(inputs.last, 'Second');
      await tester.binding.setSurfaceSize(const Size(320, 600));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpAndSettle();
      expect(field(tester, 1).controller!.text, 'First');
      expect(field(tester, 3).controller!.text, 'Second');
      reply.completeError(StateError('private-canary'));
      await tester.pumpAndSettle();
      expect(find.textContaining('private-canary'), findsNothing);
      expect(find.textContaining('Could not confirm'), findsOneWidget);
      expect(field(tester, 1).controller!.text, 'First');
      expect(field(tester, 3).controller!.text, 'Second');
    },
  );

  testWidgets('a late correction does not take focus from another draft', (
    tester,
  ) async {
    final reply = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(
      host([
        HugForm(form: board, submit: (_) => reply.future),
        HugForm(
          form: {...board, 'id': 'reply', 'button': 'Reply'},
          submit: (_) => fail('unrelated submission'),
        ),
      ]),
    );
    await tester.tap(find.text('Post'));
    await tester.pump();
    await tester.enterText(inputs.last, 'In progress');
    reply.complete({
      'errors': {'text': 'Please write a message.'},
    });
    await tester.pumpAndSettle();
    expect(find.text('Please write a message.'), findsOneWidget);
    expect(field(tester, 3).focusNode!.hasFocus, isTrue);
  });

  testWidgets('an inert replacement cannot receive a late result', (
    tester,
  ) async {
    final reply = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(
      host([HugForm(form: board, submit: (_) => reply.future)]),
    );
    await tester.tap(find.text('Post'));
    await tester.pump();
    await tester.pumpWidget(
      host([
        HugForm(form: shipping, inert: true, submit: (_) => fail('inert')),
      ]),
    );
    reply.complete({'result': 'stale'});
    await tester.pumpAndSettle();
    expect(find.text('stale'), findsNothing);
    expect(field(tester, 0).enabled, isFalse);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
  });
}
