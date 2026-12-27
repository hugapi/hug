import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

const table = {
  'kind': 'table',
  'id': 'left',
  'title': 'Left',
  'columns': ['Title'],
  'refresh': 'save',
  'filters': [
    {
      'name': 'edition',
      'label': 'Edition',
      'choices': ['Print', 'Audio'],
      'default': 'Print',
    },
    {
      'name': 'category',
      'label': 'Category',
      'choices': ['News', 'All'],
      'default': 'All',
    },
  ],
};
const writer = {
  'kind': 'form',
  'id': 'save',
  'title': 'New',
  'button': 'Save',
  'fields': [
    {'name': 'note', 'kind': 'str'},
  ],
};
const initial = {'edition': 'Print', 'category': 'All'};

void main() {
  testWidgets('each placement keeps pending filters, paging and applied state', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1100, 950);
    addTearDown(tester.view.reset);
    final reads = <Data>[];
    var writes = 0;
    Future<Data> request(Data msg) async {
      if (msg['action'] == 'open') {
        return {
          'root': {
            'kind': 'column',
            'children': [
              writer,
              {
                'kind': 'row',
                'children': [
                  table,
                  {...table, 'id': 'right', 'title': 'Right'},
                ],
              },
            ],
          },
        };
      }
      if (msg['action'] == 'submit') {
        writes++;
        return {'result': 'Saved'};
      }
      reads.add(msg);
      return {
        'rows': [
          ['${msg['id']} ${msg['page'] ?? 'first'} ${msg['filters']['category']}'],
        ],
        if (!msg.containsKey('page')) 'next': '${msg['id']}-older',
      };
    }

    Future<void> press(Finder target) async {
      await tester.ensureVisible(target);
      await tester.pumpAndSettle();
      await tester.tap(target);
      await tester.pumpAndSettle();
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    expect(reads.map((r) => r['filters']), [initial, initial]);
    expect(find.bySemanticsLabel('Apply filters · Left'), findsOneWidget);
    // Each dropdown must be independently discoverable and operable.
    expect(find.bySemanticsLabel('Edition · Left\nPrint'), findsOneWidget);
    expect(find.bySemanticsLabel('Category · Left\nAll'), findsOneWidget);
    expect(
      tester
          .widget<OutlinedButton>(find.byType(OutlinedButton).first)
          .onPressed,
      isNull,
    );
    await tester.enterText(find.byType(TextField), 'hold');
    await press(find.text('Older').last);
    await press(find.text('Older').first);
    expect(reads.last['page'], 'left-older');
    await press(find.text('All').first);
    await press(find.text('News').last);
    expect(reads, hasLength(4));
    await press(find.text('Refresh').first);
    expect(reads.last['filters'], initial);
    expect(reads.last['page'], 'left-older');
    await press(find.text('Apply filters').first);
    expect(reads.last, {
      'action': 'read',
      'id': 'left',
      'filters': {'edition': 'Print', 'category': 'News'},
    });
    expect(find.text('left first News'), findsOneWidget);
    expect(find.text('right right-older All'), findsOneWidget);
    expect(find.text('hold'), findsOneWidget);
    await press(find.text('Save'));
    expect(writes, 1);
    expect(reads, hasLength(8));
    expect(reads.last['page'], 'right-older');
    expect(reads.last['filters'], initial);
    expect(reads[6]['filters']['category'], 'News');
    expect(reads.first['filters'], initial);
  });

  testWidgets('late results and failures never restore old rows or filters', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 780);
    addTearDown(tester.view.reset);
    final stale = Completer<Data>();
    final queries = <Data>[];
    Future<Data> request(Data msg) async {
      if (msg['action'] == 'open') return {'root': table};
      queries.add(msg);
      if (queries.length == 1) return stale.future;
      if (queries.length == 2) return {'error': 'Private'};
      return {'rows': []};
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pump();
    await tester.tap(find.text('Print').last);
    await tester.pump(const Duration(milliseconds: 500));
    await tester.tap(find.text('Audio').last);
    await tester.pump(const Duration(milliseconds: 500));
    await tester.tap(find.text('Apply filters'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Could not read entries'), findsOneWidget);
    expect(find.text('Private'), findsNothing);
    stale.complete({
      'rows': [
        ['Stale'],
      ],
      'next': 'old',
    });
    await tester.pumpAndSettle();
    expect(find.text('Stale'), findsNothing);
    expect(find.text('Older'), findsNothing);
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(queries, hasLength(3));
    expect(queries.last['filters'], {'edition': 'Audio', 'category': 'All'});
    expect(find.text('No entries yet.'), findsOneWidget);
  });
}
