import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'form_updates_test.dart' show Data, page;

const items = {
  'kind': 'records',
  'name': 'ticket.items',
  'label': 'Parts',
  'max_items': 2,
  'item_fields': [
    {'kind': 'str', 'name': 'name', 'label': 'Name'},
    {'kind': 'int', 'name': 'minutes', 'label': 'Minutes', 'default': 0},
    {
      'kind': 'choice',
      'name': 'color',
      'label': 'Color',
      'choices': ['Blue', 'Red'],
      'default': 'Blue',
    },
    {'kind': 'bool', 'name': 'packed', 'label': 'Packed', 'default': false},
    {'kind': 'str', 'name': 'memo', 'label': 'Memo', 'nullable': true},
  ],
};

void main() {
  final inputs = find.byType(TextField);
  final add = find.text('Add item to Parts');
  final save = find.text('Save');
  Future<void> press(WidgetTester t, Finder node) async {
    await t.ensureVisible(node);
    await t.tap(node);
    await t.pumpAndSettle();
  }

  testWidgets(
    'Repeated rows send typed scalar drafts, retain missing vs empty and preserve row identities',
    (t) async {
      final sent = <Data>[];
      await t.pumpWidget(
        page(
          [items],
          (values) async {
            sent.add(values);
            if (sent.length == 1) {
              return {
                'errors': {'ticket.items[1].minutes': 'Use a positive count.'},
              };
            }
            return {'result': 'Saved'};
          },
          options: {
            'focus_on_success': 'ticket.items',
            'clear_on_success': ['ticket.items'],
          },
        ),
      );
      await press(t, add);
      expect(t.widget<TextField>(inputs.first).focusNode!.hasFocus, isTrue);
      await t.enterText(inputs.first, 'old');
      await press(t, add);
      expect(
        t.widget<OutlinedButton>(find.bySubtype<OutlinedButton>()).onPressed,
        isNull,
      );
      expect(find.text('Maximum of 2 items.'), findsOneWidget);
      await t.enterText(inputs.at(3), 'kept');
      await t.enterText(inputs.at(4), '-1');
      await press(t, find.text('Parts 2 · Packed'));
      await press(t, save);
      expect(sent.single, {
        'ticket.items': [
          {
            'name': 'old',
            'minutes': '0',
            'color': 'Blue',
            'packed': false,
            'memo': null,
          },
          {
            'name': 'kept',
            'minutes': '-1',
            'color': 'Blue',
            'packed': true,
            'memo': null,
          },
        ],
      });
      final draft = t.widget<TextField>(inputs.at(4));
      expect(draft.focusNode!.hasFocus, isTrue);
      await press(t, find.bySemanticsLabel('Remove Parts 1'));
      expect(
        t.widget<TextField>(inputs.at(1)).controller,
        same(draft.controller),
      );
      expect(find.text('Use a positive count.'), findsOneWidget);
      expect(find.text('old'), findsNothing);
      await t.enterText(inputs.at(1), '9');
      await press(t, find.text('Use null for Parts 1 · Memo'));
      await press(t, save);
      expect(sent.last, {
        'ticket.items': [
          {
            'name': 'kept',
            'minutes': '9',
            'color': 'Blue',
            'packed': true,
            'memo': '',
          },
        ],
      });
      expect(find.byType(TextField), findsNothing);
      expect(
        t
            .widget<OutlinedButton>(find.bySubtype<OutlinedButton>())
            .focusNode!
            .hasFocus,
        isTrue,
      );
    },
  );

  testWidgets(
    'An inert record preview shows a template and never dispatches a row',
    (t) async {
      final sent = <Data>[];
      Future<Data> submit(Data values) async {
        sent.add(values);
        return {'result': 'Saved'};
      }

      await t.pumpWidget(page([items], submit, inert: true));
      expect(t.widget<TextField>(inputs.first).enabled, isFalse);
      expect(
        t.widget<OutlinedButton>(find.bySubtype<OutlinedButton>()).onPressed,
        isNull,
      );
      await t.pumpWidget(page([items], submit));
      expect(inputs, findsNothing);
      await press(t, save);
      expect(sent.single, {'ticket.items': []});
    },
  );

  testWidgets(
    'Row defaults keep exact values and duplicate entries across a confirmation',
    (t) async {
      final sent = <Data>[];
      const row = {'name': 'Bolt', 'minutes': 7, 'memo': 'part'};
      await t.pumpWidget(
        page(
          [
            {
              ...items,
              'default': [row, row],
            },
          ],
          (values) async {
            sent.add(values);
            return {'result': 'Saved'};
          },
          options: {'confirmation': 'Record two parts?'},
        ),
      );
      expect(find.text('Bolt'), findsNWidgets(2));
      await press(t, save);
      expect(sent, isEmpty);
      await press(t, find.text('Cancel'));
      expect(find.text('part'), findsNWidgets(2));
      await press(t, save);
      await press(t, find.text('Confirm'));
      expect(sent.single, {
        'ticket.items': [
          for (var i = 0; i < 2; i++)
            {
              'name': 'Bolt',
              'minutes': '7',
              'memo': 'part',
              'packed': false,
              'color': 'Blue',
            },
        ],
      });
    },
  );

  testWidgets(
    'A dependency follows the current row after its sibling is removed',
    (t) async {
      final sent = <Data>[];
      await t.pumpWidget(
        page(
          [
            {
              ...items,
              'item_fields': [
                {
                  'name': 'alarm',
                  'kind': 'bool',
                  'label': 'Alarm',
                  'default': false,
                  'available_if': {
                    'field': 'length',
                    'op': 'positive',
                    'message': 'Duration required.',
                  },
                },
                {
                  'name': 'length',
                  'kind': 'int',
                  'label': 'Length',
                  'default': 0,
                  'duration_unit': 'minutes',
                },
              ],
            },
          ],
          (values) async {
            sent.add(values);
            return {
              'errors': {'ticket.items[0].alarm': 'Duration required.'},
            };
          },
        ),
      );
      await press(t, add);
      await press(t, add);
      await t.enterText(inputs.last, '7');
      await t.pumpAndSettle();
      final boxes = find.byType(CheckboxListTile);
      expect(t.widget<CheckboxListTile>(boxes.first).onChanged, isNull);
      expect(t.widget<CheckboxListTile>(boxes.last).onChanged, isNotNull);
      await press(t, find.text('Parts 2 · Alarm'));
      await press(t, find.bySemanticsLabel('Remove Parts 1'));
      await t.enterText(inputs, '0');
      await press(t, save);
      expect(sent.single, {
        'ticket.items': [
          {'length': '0', 'alarm': true},
        ],
      });
      expect(t.widget<CheckboxListTile>(boxes).focusNode!.hasFocus, isTrue);
      await t.enterText(inputs, '6');
      await t.pumpAndSettle();
      expect(find.text('Duration required.'), findsNothing);
    },
  );

  testWidgets('A schema change drops retired child fields and their payloads', (
    t,
  ) async {
    final sent = <Data>[];
    Future<Data> submit(Data values) async {
      sent.add(values);
      return {'result': 'Saved'};
    }

    await t.pumpWidget(page([items], submit));
    await press(t, add);
    await t.enterText(inputs.first, 'retired');
    await t.pumpWidget(
      page([
        {
          ...items,
          'item_fields': [
            {'name': 'code', 'kind': 'str', 'label': 'Code'},
          ],
        },
      ], submit),
    );
    await t.pumpAndSettle();
    expect(inputs, findsNothing);
    await press(t, add);
    await t.enterText(inputs, '007');
    await press(t, save);
    expect(sent.single, {
      'ticket.items': [
        {'code': '007'},
      ],
    });
  });
}
