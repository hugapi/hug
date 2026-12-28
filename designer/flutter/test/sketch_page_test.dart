import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _sketch = {
  'kind': 'column',
  'children': [
    {'kind': 'heading', 'text': 'Repair night', 'level': 1},
    {
      'kind': 'row',
      'children': [
        {'kind': 'text', 'text': 'Welcome, neighbors!'},
        {'kind': 'text', 'text': 'Bring a lamp.'},
      ],
    },
  ],
};

void main() {
  testWidgets(
    'Try navigation and reorder draft pages before generating Python',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(360, 780);
      addTearDown(t.view.resetDevicePixelRatio);
      addTearDown(t.view.resetPhysicalSize);
      final calls = <Data>[];
      Future<Data> request(Data msg) async {
        calls.add(msg);
        if (msg['op'] == 'actors') return {'actors': [], 'targets': []};
        return {
          'settings': 'app.py',
          'diff': '+ hug.site(...)',
          'digest': 'abc',
          'review': ['Check visible pages'],
        };
      }

      await t.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => editPages(context, request, const {
                  'can_create': true,
                }, sketchRoot: _sketch),
                child: const Text('Start'),
              ),
            ),
          ),
        ),
      );
      Future<void> click(String label) async {
        final target = ['Home', 'Tool care'].contains(label)
            ? find.widgetWithText(ChoiceChip, label)
            : find.text(label).first;
        await t.ensureVisible(target);
        await t.pumpAndSettle();
        await t.tap(target);
        await t.pumpAndSettle();
      }

      Future<void> fill(String label, String value) async {
        final field = find.byWidgetPredicate(
          (w) => w is TextField && w.decoration?.labelText == label,
        );
        await t.ensureVisible(field);
        await t.enterText(field, value);
        await t.pumpAndSettle();
      }

      await click('Start');
      await click('Add linked page');
      await click('Review Python');
      expect(calls, hasLength(1));
      await fill('Destination title', 'Tool care');
      await fill('Page text', 'Wash and dry.');
      await click('Item 2 · row');
      expect(
        find.textContaining('Keep one item on the first page'),
        findsOneWidget,
      );
      await click('Item 2 · row');
      expect(
        find.textContaining('Keep one item on the first page'),
        findsNothing,
      );
      await click('Item 2 · row');
      await click('Add linked page');
      await fill('Destination title', 'Hours');
      await fill('Destination route', '/times');
      await fill('Destination function', 'times');
      await click('Move earlier');
      await click('Home');
      expect(find.text('Repair night'), findsOneWidget);
      await click('Tool care');
      expect(find.text('Preview · /tool-care'), findsOneWidget);
      await click('Remove destination');
      await click('Keep page');
      await click('Review Python');
      expect(calls, hasLength(2));
      final proposal = calls.last;
      expect(proposal['mode'], 'review');
      expect(proposal['navigation'], [
        ['Home', '/'],
        ['Hours', '/times'],
        ['Tool care', '/tool-care'],
      ]);
      final nodes = _sketch['children'] as List;
      expect(proposal['intent']['root'], {
        'kind': 'column',
        'children': [nodes.first],
      });
      expect(proposal['siblings'][1]['root']['children'][2], nodes.last);
      expect(proposal['siblings'][0]['name'], 'times');
      expect(proposal['siblings'][1]['name'], 'show_tool_care');
      expect(
        proposal['siblings'][1]['root']['children'][1]['text'],
        'Wash and dry.',
      );
      expect(t.takeException(), isNull);
    },
  );

  testWidgets('Promote one canvas sketch through reviewed page creation', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(360, 780);
    addTearDown(t.view.resetDevicePixelRatio);
    addTearDown(t.view.resetPhysicalSize);
    final calls = <Data>[];
    var exists = false;
    const review = {
      'settings': 'club.py',
      'diff': '+    hug.heading("Repair night")',
      'digest': 'reviewed',
      'review': ['Check access before sharing the page.'],
    };
    Future<Data> request(Data msg) async {
      calls.add(msg);
      switch (msg['op']) {
        case 'actors':
          if (calls.length == 1) {
            return {
              'recovery': [
                <String, dynamic>{'reason': 'Interrupted write'},
              ],
            };
          }
          return {
            'actors': [
              {'target': 0, 'file': 'auth.py', 'name': 'identify'},
            ],
            'targets': [
              if (exists)
                {
                  'target': 5,
                  'file': 'club.py',
                  'name': 'club',
                  'surfaces': ['page'],
                },
            ],
          };
        case 'create':
          if (msg['mode'] == 'review') return review;
          exists = true;
          return {'target': 5};
        case 'open':
          return {
            'revision': 'r1',
            'settings': 'club.py',
            'name': 'club',
            'page': {
              'name': 'club',
              'route': '/club',
              'root': {
                'kind': 'heading',
                'properties': {
                  'text': {'value': 'Repair night'},
                },
              },
            },
          };
        case 'history':
          if (msg['digest'] == null) return {...review, 'removing': exists};
          exists = !exists;
          return {'target': 5, 'removed': !exists};
        default:
          throw StateError('Unexpected operation');
      }
    }

    Future<void> tap(Finder item) async {
      await t.ensureVisible(item);
      await t.pumpAndSettle();
      await t.tap(item);
      await t.pumpAndSettle();
    }

    Future<void> click(String label) => tap(find.text(label));
    Future<void> approve() async {
      final save = find.widgetWithText(FilledButton, 'Save changes');
      expect(t.widget<FilledButton>(save).onPressed, isNull);
      await click('I reviewed the Python, access and effects.');
      await click('Save changes');
    }

    Finder input(String label) => find.byWidgetPredicate(
      (w) => w is TextField && w.decoration?.labelText == label,
    );
    await t.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => editPages(context, request, const {
                'can_create': true,
              }, sketchRoot: _sketch),
              child: const Text('Start'),
            ),
          ),
        ),
      ),
    );
    await click('Start');
    expect(find.text('Finish recovery before editing pages.'), findsOneWidget);
    expect(find.text('Review Python'), findsNothing);
    await tap(find.byTooltip('Reload from disk'));
    expect(calls.map((c) => c['op']), ['actors', 'actors']);
    expect(find.text('Repair night'), findsOneWidget);
    expect(find.text('0.1 · Row'), findsOneWidget);
    expect(find.text('Welcome, neighbors!'), findsOneWidget);
    expect(find.text('Bring a lamp.'), findsOneWidget);
    expect(input('Page heading'), findsNothing);
    expect(input('Introduction'), findsNothing);
    expect(find.text('Add a form or table'), findsNothing);

    await t.enterText(input('New Python file'), 'club.py');
    await t.enterText(input('Page function'), 'club');
    await t.enterText(input('Route'), '/club');
    await click('Access provider');
    await tap(find.text('identify · auth.py').last);
    await click('Review Python');
    const command = {
      'op': 'create',
      'intent': {
        'kind': 'create_page',
        'path': 'club.py',
        'name': 'club',
        'route': '/club',
        'root': _sketch,
      },
      'actor': {'path': 'auth.py', 'name': 'identify'},
    };
    expect(calls.last, {...command, 'mode': 'review'});
    await click('Back');
    expect(exists, isFalse);
    await click('Review Python');
    await approve();
    expect(calls.where((m) => m['mode'] == 'save').single, {
      ...command,
      'mode': 'save',
      'digest': 'reviewed',
      'acknowledged': true,
    });
    expect(calls.last, {'op': 'open', 'target': 5});
    await click('Undo');
    expect(calls.last, {'op': 'history', 'target': 5});
    await approve();
    expect(exists, isFalse);
    await click('Redo');
    await approve();
    expect(calls.last, {'op': 'open', 'target': 5});
    await click('Undo');
    await approve();
    await click('New page');
    expect(input('Page heading'), findsOneWidget);
    expect(find.text('Canvas content'), findsNothing);
  });
}
