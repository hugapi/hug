import 'dart:convert';
import 'dart:ui' show PointerDeviceKind;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart' show Data, projection;
import 'package:material_ui/material_ui.dart';

const _diff = '+[calculate_shipping.fields.weight]\n+label = "Parcel mass"';
const _labelChange = {
  'fields': {
    'weight': {'label': 'Parcel mass'},
  },
};

class _Session {
  final calls = <Data>[];
  int reviews = 0;
  bool stale = false;

  Data shipping(Data overrides) => {
    'name': 'calculate_shipping',
    'revision': 'current',
    'settings': 'rates.hug.toml',
    'fields': [
      <String, dynamic>{
        'name': 'weight',
        'control': 'number',
        'type': 'float',
        'required': true,
        'choices': [],
      },
      {
        'name': 'express',
        'control': 'checkbox',
        'type': 'bool',
        'required': false,
        'choices': [],
      },
    ],
    'defaults': {
      'button': {'value': 'Calculate Shipping'},
      'order': {
        'value': ['weight', 'express'],
      },
      'fields': {
        for (final name in ['weight', 'express'])
          name: {
            'label': {'value': name == 'weight' ? 'Weight' : 'Express'},
            'hint': {'value': null},
          },
      },
    },
    'overrides': overrides,
  };

  Future<Data> request(Data message) async {
    calls.add(message);
    if (message['op'] == 'save' && stale) {
      return {'ok': false, 'error': 'Settings changed on disk.'};
    }
    final result = switch (message['op']) {
      'project' => {
        'targets': [
          {
            'target': 3,
            'file': 'rates.py',
            'name': 'calculate_shipping',
            'surfaces': [],
          },
          {
            'target': 5,
            'file': 'rates.py',
            'name': 'estimate_delivery',
            'surfaces': [],
          },
        ],
      },
      'open' when message['target'] == 3 => shipping({}),
      'review' => {'diff': _diff, 'digest': 'approval-${++reviews}'},
      'save' => shipping(message['overrides']),
      _ => throw StateError('Unexpected request ${message['op']}'),
    };
    return {'ok': true, 'result': result};
  }

  List<String> get operations => [
    for (final call in calls) call['op'] as String,
  ];
}

Finder _input(String label) => find.byWidgetPredicate(
  (widget) => widget is TextField && widget.decoration?.labelText == label,
);

Future<_Session> _open(WidgetTester tester) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = const Size(1280, 920);
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.view.resetPhysicalSize);
  final session = _Session();
  await tester.pumpWidget(Studio(request: session.request));
  await tester.pumpAndSettle();
  expect(session.operations, ['project', 'open']);
  expect(find.byType(HugForm), findsOneWidget);
  return session;
}

Future<void> _edit(WidgetTester tester, [String value = 'Parcel mass']) async {
  await tester.enterText(_input('Label for weight'), value);
  await tester.pumpAndSettle();
  expect(_input('$value (required)'), findsOneWidget);
}

Future<void> _dialog(WidgetTester tester, Finder trigger, String title) async {
  await tester.tap(trigger);
  // The editor displays an indeterminate progress bar behind the modal.
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
  expect(find.text(title), findsOneWidget);
}

Future<void> _review(WidgetTester tester) async {
  await _dialog(tester, find.text('Review changes'), 'Review rates.hug.toml');
  expect(find.text(_diff), findsOneWidget);
}

void main() {
  testWidgets(
    'Field ordering buttons name the field and direction after a move',
    (tester) async {
      final session = await _open(tester);

      void checkOrder(String first, String last) {
        for (final (label, enabled) in [
          ('Move $first up', false),
          ('Move $first down', true),
          ('Move $last up', true),
          ('Move $last down', false),
        ]) {
          expect(
            tester.getSemantics(find.bySemanticsLabel(label)),
            isSemantics(
              label: label,
              isButton: true,
              isEnabled: enabled,
              hasTapAction: enabled,
            ),
          );
        }
      }

      checkOrder('weight', 'express');
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      addTearDown(mouse.removePointer);
      final position = tester.getCenter(
        find.bySemanticsLabel('Move weight down'),
      );
      await mouse.addPointer(location: position);
      await mouse.down(position);
      await mouse.up();
      await tester.pumpAndSettle();
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(find.text('Move express down'), findsOneWidget);
      checkOrder('express', 'weight');
      expect(session.operations, ['project', 'open']);
    },
  );

  testWidgets(
    'A helper before two pages opens the page picker, while explicit helper selection stays put',
    (t) async {
      final session = _Session();
      const project = {
        'targets': [
          {
            'target': 3,
            'file': 'rates.py',
            'name': 'calculate_shipping',
            'surfaces': [],
          },
          {
            'target': 6,
            'file': 'rates.py',
            'name': 'quote',
            'surfaces': ['page'],
          },
          {
            'target': 9,
            'file': 'rates.py',
            'name': 'packing',
            'surfaces': ['page'],
          },
        ],
      };
      Future<Data> call(Data request) async {
        if (request['op'] == 'open' && request['target'] == 3)
          return session.request(request);
        session.calls.add(request);
        if (const ['project', 'actors', 'rescan'].contains(request['op']))
          return {'ok': true, 'result': project};
        final first = request['target'] == 6;
        final name = first ? 'quote' : 'packing';
        return {
          'ok': true,
          'result': {
            'name': name,
            'settings': 'rates.py',
            'revision': 'v1',
            'page': {
              'name': name,
              'route': first ? '/' : '/packing',
              'root': {
                'kind': 'heading',
                'properties': {
                  'text': {
                    'value': first ? 'Shipping calculator' : 'Packing guide',
                  },
                },
              },
            },
          },
        };
      }

      await t.pumpWidget(Studio(request: call));
      await t.pumpAndSettle();
      expect(find.text('Open page'), findsOneWidget);
      expect(find.text('Shipping calculator'), findsOneWidget);
      expect(
        session.calls
            .where((r) => r['op'] == 'open')
            .map((e) => e['target'])
            .toSet(),
        {6},
      );
      await t.tap(find.text('Open page'));
      await t.pumpAndSettle();
      await t.tap(find.text('packing · rates.py').last);
      await t.pumpAndSettle();
      expect(find.text('Packing guide'), findsOneWidget);
      expect(session.calls.last, {'op': 'open', 'target': 9});
      await t.tap(find.byTooltip('Close pages'));
      await t.pumpAndSettle();
      expect(session.calls.last, {'op': 'open', 'target': 9});
      await t.tap(find.text('Edit page'));
      await t.pumpAndSettle();
      expect(find.text('Packing guide'), findsOneWidget);
      await t.tap(find.text('Project'));
      await t.pumpAndSettle();
      await t.tap(find.text('calculate_shipping'));
      await t.pumpAndSettle();
      expect(session.calls.last, {'op': 'open', 'target': 3});
      expect(find.byType(HugForm), findsOneWidget);
      await t.tap(find.text('Python function'));
      await t.pumpAndSettle();
      await t.tap(find.text('rates.py  /  quote').last);
      await t.pumpAndSettle();
      expect(find.text('Shipping calculator'), findsOneWidget);
      await t.tap(find.byTooltip('Close pages'));
      await t.pumpAndSettle();
      await t.tap(find.text('Python function'));
      await t.pumpAndSettle();
      await t.tap(find.text('rates.py  /  calculate_shipping').last);
      await t.pumpAndSettle();
      expect(session.calls.last, {'op': 'open', 'target': 3});
      expect(find.byType(HugForm), findsOneWidget);
      await t.tap(find.byIcon(Icons.refresh));
      await t.pumpAndSettle();
      expect(session.calls.last, {'op': 'open', 'target': 3});
      expect(find.byType(HugForm), findsOneWidget);
    },
  );

  testWidgets(
    'Public record leaves and repeatable text use inert sample controls',
    (tester) async {
      final doc = jsonDecode(jsonEncode(_Session().shipping({}))) as Data;
      final defaults = doc['defaults'];
      defaults['order']['value'] = ['parcel.weight', 'tags'];
      final sample = defaults['fields']['weight'];
      defaults['fields'] = <String, dynamic>{
        'parcel.weight': sample,
        'tags': sample,
      };
      doc['fields'] = <Data>[
        {
          ...doc['fields'][0] as Data,
          'name': 'parcel.weight',
          'record_label': 'Parcel · Weight',
        },
        {
          ...doc['fields'][0] as Data,
          'name': 'tags',
          'control': 'repeatable_text',
          'max_items': 128,
          'type': 'list[str]',
        },
      ];
      final form = projection(doc, {
        'fields': {
          'tags': {'label': 'Tags'},
        },
      });
      expect(form['fields'][0]['label'], 'Parcel · Weight');
      expect(form['fields'][1]['default'], ['Example']);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugForm(
              form: form,
              inert: true,
              submit: (_) => throw StateError('no submit'),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('Add item to Tags'), findsOneWidget);
      for (final input in tester.widgetList<TextField>(
        find.byType(TextField),
      )) {
        expect(input.enabled, isFalse);
      }
      doc['fields'][0]['control'] = 'textarea';
      doc['preview_rows'] = {'parcel.weight': 3};
      expect(projection(doc, {})['fields'][0]['rows'], 3);
      expect(
        projection(doc, {
          'fields': {
            'parcel.weight': {'rows': 6},
          },
        })['fields'][0]['rows'],
        6,
      );
      doc['fields'][0]['name'] = 'parcel._weight';
      defaults['order']['value'] = ['parcel._weight', 'tags'];
      expect(() => projection(doc, {}), throwsFormatException);
    },
  );
  testWidgets('selected text displays its source reason and remains inert', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1280, 920);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    const reason = 'Explicit selection passes raw text. Python type unknown.';
    final session = _Session();
    await tester.pumpWidget(
      Studio(
        request: (request) async {
          final response = await session.request(request);
          if (request['op'] == 'open') {
            final field = response['result']['fields'][0] as Data;
            field['type'] = null;
            field['control'] = 'text';
            field['reason'] = reason;
          }
          return response;
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text(reason), findsOneWidget);
    expect(
      tester.widget<TextField>(_input('Weight (required)')).enabled,
      isFalse,
    );
    expect(session.operations, ['project', 'open']);
  });
  testWidgets(
    'nullable text stays distinct from empty text in the inert form',
    (tester) async {
      final doc = jsonDecode(jsonEncode(_Session().shipping({}))) as Data;
      doc['fields'][0] = {
        'name': 'weight',
        'control': 'nullable_text',
        'type': 'str | None',
        'required': false,
        'choices': [],
      };
      final form = projection(doc, {});
      expect(form['fields'][0]['default'], isNull);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugForm(
              form: form,
              inert: true,
              submit: (_) => throw StateError('inert'),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final toggle = tester.widget<CheckboxListTile>(
        find.widgetWithText(CheckboxListTile, 'Use null for Weight'),
      );
      expect(toggle.value, isTrue);
      expect(toggle.onChanged, isNull);
    },
  );

  testWidgets('preview shows synthetic values and cannot submit', (
    tester,
  ) async {
    final session = await _open(tester);
    final preview = find.byType(HugForm);
    expect(tester.widget<HugForm>(preview).inert, isTrue);
    final input = tester.widget<TextField>(_input('Weight (required)'));
    expect(input.enabled, isFalse);
    expect(input.controller!.text, '10');
    final submit = find.descendant(
      of: preview,
      matching: find.byType(FilledButton),
    );
    expect(tester.widget<FilledButton>(submit).onPressed, isNull);
    expect(
      tester
          .widget<CheckboxListTile>(
            find.descendant(
              of: preview,
              matching: find.byType(CheckboxListTile),
            ),
          )
          .onChanged,
      isNull,
    );
    await tester.tap(submit);
    await tester.pumpAndSettle();
    expect(session.operations, ['project', 'open']);
  });

  testWidgets('undo and redo change the draft and preview together', (
    tester,
  ) async {
    final session = await _open(tester);
    await _edit(tester, 'Parcel');
    await _edit(tester);
    await tester.tap(find.bySemanticsLabel('Undo'));
    await tester.pumpAndSettle();
    expect(_input('Weight (required)'), findsOneWidget);
    expect(
      tester.widget<TextField>(_input('Label for weight')).controller!.text,
      'Weight',
    );
    await tester.tap(find.bySemanticsLabel('Redo'));
    await tester.pumpAndSettle();
    expect(_input('Parcel mass (required)'), findsOneWidget);
    expect(
      tester.widget<TextField>(_input('Label for weight')).controller!.text,
      'Parcel mass',
    );
    expect(session.operations, ['project', 'open']);
  });

  testWidgets('cancelling a function switch restores the picker and draft', (
    tester,
  ) async {
    final session = await _open(tester);
    await _edit(tester);
    final picker = find.byType(DropdownButton<int>);
    await tester.tap(picker);
    await tester.pumpAndSettle();
    await _dialog(
      tester,
      find.textContaining('estimate_delivery').last,
      'Discard the draft?',
    );
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(tester.widget<DropdownButton<int>>(picker).value, 3);
    expect(_input('Parcel mass (required)'), findsOneWidget);
    expect(session.operations, ['project', 'open']);
  });

  testWidgets('cancel preserves edits and only a new approval can save', (
    tester,
  ) async {
    final session = await _open(tester);
    await _edit(tester);
    await _review(tester);
    expect(session.calls.last, {
      'op': 'review',
      'target': 3,
      'revision': 'current',
      'overrides': _labelChange,
    });
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(session.operations, ['project', 'open', 'review']);
    expect(_input('Parcel mass (required)'), findsOneWidget);
    await _review(tester);
    expect(session.calls.last, session.calls[2]);
    await tester.tap(find.text('Save changes'));
    await tester.pumpAndSettle();
    expect(session.operations, ['project', 'open', 'review', 'review', 'save']);
    expect(session.calls.last, {
      'op': 'save',
      'digest': 'approval-2',
      'target': 3,
      'revision': 'current',
      'overrides': _labelChange,
    });
    expect(find.textContaining('Saved rates.hug.toml'), findsOneWidget);
  });

  testWidgets('a refused save leaves the draft visible without retrying', (
    tester,
  ) async {
    final session = await _open(tester);
    session.stale = true;
    await _edit(tester);
    await _review(tester);
    await tester.tap(find.text('Save changes'));
    await tester.pumpAndSettle();
    expect(find.text('Settings changed on disk.'), findsOneWidget);
    expect(_input('Parcel mass (required)'), findsOneWidget);
    expect(session.operations, ['project', 'open', 'review', 'save']);
  });
  for (final extra in [false, true]) {
    testWidgets('repair requires a choice and review (extra input: $extra)', (
      tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(1280, 920);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final session = _Session();
      final repairs = <Data>[];
      bool renamed = false;
      Future<Data> request(Data message) async {
        if (message['op'] == 'rescan') {
          renamed = true;
          return session.request({'op': 'project'});
        }
        if (renamed && message['op'] == 'open') {
          return {
            'ok': true,
            'result': {
              'name': 'calculate_shipping',
              'settings': 'rates.hug.toml',
              'revision': 'issued',
              'repair': {
                'stale': {
                  'mass': ['label', 'order'],
                },
                'fields': ['weight', 'express', if (extra) 'volume'],
                'candidates': ['weight', if (extra) 'volume'],
                'order': ['express', 'mass'],
              },
            },
          };
        }
        if (message['op'] == 'repair') {
          repairs.add(message);
          return {
            'ok': true,
            'result': message['mode'] == 'review'
                ? {'diff': _diff, 'digest': 'approved'}
                : session.shipping(_labelChange),
          };
        }
        return session.request(message);
      }

      await tester.pumpWidget(Studio(request: request));
      await tester.pumpAndSettle();
      Future<void> tap(Finder finder) async {
        await tester.tap(finder);
        await tester.pumpAndSettle();
      }

      await tap(find.bySemanticsLabel('Refresh from disk'));
      expect(find.byType(HugForm), findsNothing);
      final mapping = find.text('mass to weight');
      final review = find.widgetWithText(FilledButton, 'Review changes');
      expect(tester.widget<FilledButton>(review).onPressed, isNull);
      expect(find.text('mass to express'), findsNothing);
      expect(
        find.text('mass to volume'),
        extra ? findsOneWidget : findsNothing,
      );
      final order = find.text(extra ? 'Use Python order' : 'Keep saved order');
      await tap(order);
      expect(tester.widget<FilledButton>(review).onPressed, isNull);
      await tap(mapping);
      await tap(find.bySemanticsLabel('Undo'));
      expect(tester.widget<FilledButton>(review).onPressed, isNull);
      await tap(find.bySemanticsLabel('Redo'));
      await tap(find.text('Cancel repair'));
      expect(tester.widget<FilledButton>(review).onPressed, isNull);
      expect(repairs, isEmpty);
      await tap(mapping);
      expect(tester.widget<FilledButton>(review).onPressed, isNull);
      await tap(order);
      await _review(tester);
      await tap(find.text('Cancel'));
      expect(repairs, hasLength(1));
      await _review(tester);
      await tap(find.text('Save changes'));
      final payload = {
        'op': 'repair',
        'target': 3,
        'revision': 'issued',
        'plan': {
          'fields': {'mass': 'weight'},
          'order': extra ? 'reset' : 'remap',
        },
      };
      expect(repairs, [
        {...payload, 'mode': 'review'},
        {...payload, 'mode': 'review'},
        {...payload, 'mode': 'save', 'digest': 'approved'},
      ]);
      expect(find.byType(HugForm), findsOneWidget);
      expect(find.text('Repair renamed inputs'), findsNothing);
    });
  }
}
