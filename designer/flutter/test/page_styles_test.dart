import 'package:hug_studio_flutter/controls.dart' show HugRecords;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _project = {
  'targets': [
    {
      'target': 3,
      'name': 'home',
      'file': 'app.py',
      'surfaces': ['page'],
    },
  ],
};
const _ack = 'I reviewed the page styles and affected previews.';

class _Host {
  Data rules = {}, previous = {};
  Data extra = {};
  String scope = 'desk/app.py:home';
  bool stale = false;
  final calls = <Data>[];
  int writes = 0;

  Future<Data> call(Data message) async {
    calls.add(message);
    switch (message['op']) {
      case 'actors':
        return _project;
      case 'open':
        return {
          'revision': 'source',
          'layout_revision': 'styles$writes',
          'actor': {'name': 'identify', 'path': 'app.py', 'line': 12},
          'readonly': 'Check access',
          'name': 'home',
          'settings': 'app.py',
          'appearance': <Data>[
            {
              'scope': 'project',
              'rules': {
                'shared': {'scale': 110},
              },
            },
            {'scope': 'desk/', 'rules': <String, dynamic>{}},
            {
              'scope': 'desk/app.py',
              'rules': {
                'shared': {'spacing': 24},
              },
            },
            {'scope': scope, 'rules': rules},
          ],
          'page': {
            'name': 'home',
            'route': '/',
            'root': {
              'kind': 'heading',
              'properties': {
                'text': {'value': 'Fictional desk'},
              },
            },
          },
          ...extra,
        };
      case 'page_style':
      case 'page_style_undo':
        if (!message.containsKey('digest')) {
          return {
            'review': ['Style only'],
            'diff': '+ example',
            'digest': 'plan$writes',
          };
        }
        if (stale) throw const FormatException('Layout changed on disk.');
        final next = message['op'] == 'page_style'
            ? message['rules'] as Data
            : previous;
        previous = rules;
        rules = next;
        writes++;
        return {'saved': true, 'reverse': 'undo$writes'};
      default:
        throw StateError('Unexpected request');
    }
  }

  Future<void> open(WidgetTester t) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1510, 1030);
    addTearDown(t.view.reset);
    await t.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () => editPages(context, call, _project, target: 3),
              child: const Text('Start'),
            ),
          ),
        ),
      ),
    );
    await click(t, 'Start');
  }
}

Future<void> tap(WidgetTester t, Finder item) async {
  await t.ensureVisible(item);
  await t.pumpAndSettle();
  await t.tap(item);
  await t.pumpAndSettle();
}

Future<void> click(WidgetTester t, String label) => tap(t, find.text(label));
Future<void> approve(WidgetTester t) async {
  expect(find.text('Review page styles'), findsOneWidget);
  expect(find.text('hug.layout.toml'), findsOneWidget);
  expect(find.text('Style only'), findsOneWidget);
  expect(
    t
        .widget<FilledButton>(find.widgetWithText(FilledButton, 'Save changes'))
        .onPressed,
    isNull,
  );
  await click(t, _ack);
  await click(t, 'Save changes');
}

void main() {
  testWidgets(
    'Reset only the matched table view and keep size changes available',
    (t) async {
      final host = _Host()
        ..extra = {
          'actor': null,
          'readonly': null,
          'placement_results': {
            'recent': {
              'narrow': {'kind': 'cards'},
              'wide': {'kind': 'table'},
            },
          },
          'page': {
            'name': 'home',
            'route': '/',
            'root': {
              'kind': 'column',
              'children': [
                {
                  'kind': 'table',
                  'target': 'recent',
                  'fields': ['title', 'author'],
                  'properties': <String, dynamic>{},
                },
              ],
            },
          },
        };
      await host.open(t);
      await click(t, 'Table settings');
      expect(
        find.textContaining('This view uses title, author'),
        findsOneWidget,
      );
      await click(t, 'Compare page sizes');
      expect(find.byType(HugRecords), findsNWidgets(2));
      await tap(t, find.byTooltip('Close page preview'));
      await click(t, 'Cancel');
      await click(t, 'Reset table view');
      await click(t, 'Compare page sizes');
      expect(find.byType(HugRecords), findsNothing);
      await tap(t, find.byTooltip('Close page preview'));
      await click(t, 'Review reset');
      expect(host.calls.last, {
        'op': 'page_style',
        'target': 3,
        'revision': 'source',
        'layout_revision': 'styles0',
        'placement': 'recent',
        'reset_result': true,
        'rules': {},
      });
      expect(host.writes, 0);
      await approve(t);
      expect(host.writes, 1);
    },
  );
  for (final kind in ['form', 'table']) {
    testWidgets(
      'Style only the explicit $kind key, skipping the nested namespace',
      (t) async {
        final node = <String, dynamic>{
          'kind': kind,
          'target': 'save',
          'fields': <String>[],
          'properties': {
            'key': {'value': 'entry'},
          },
        };
        final host = _Host()
          ..rules = {
            'shared': {'scale': 125},
          }
          ..extra = {
            'actor': null,
            'readonly': null,
            'site': {'accent': '#175A62'},
            'placement_styles': {'entry': <String, dynamic>{}},
            'page': {
              'name': 'home',
              'route': '/',
              'root': {
                'kind': 'column',
                'children': [
                  node,
                  {
                    'kind': 'row',
                    'properties': {
                      'key': {'value': 'group'},
                    },
                    'children': [node],
                  },
                ],
              },
            },
          };
        await host.open(t);
        await click(t, 'Style $kind · entry');
        expect(
          find.text('Inherits 125% from desk/app.py:home · Shared'),
          findsOneWidget,
        );
        await tap(t, find.byKey(const ValueKey('style:scale')));
        expect(find.byKey(const ValueKey('style:spacing')), findsNothing);
        expect(find.textContaining('hug.site sets Accent'), findsOneWidget);
        await tap(t, find.text('150%').last);
        await click(t, 'Compare page sizes');
        await tap(t, find.byTooltip('Preview 2 style sources'));
        expect(find.text('Text size · 150%'), findsOneWidget);
        expect(find.text('desk/app.py:home/entry · shared'), findsOneWidget);
        expect(
          find.text('Inherits 125% from desk/app.py:home · shared'),
          findsOneWidget,
        );
        await click(t, 'Close');
        await tap(t, find.byTooltip('Close page preview'));
        await click(t, 'Review styles');
        expect(host.calls.last, {
          'op': 'page_style',
          'target': 3,
          'layout_revision': 'styles0',
          'revision': 'source',
          'placement': 'entry',
          'rules': {
            'shared': {'scale': 150},
          },
        });
        await click(t, 'Back');
        await click(t, 'Reset control styles');
        await click(t, 'Review styles');
        expect(host.calls.last['rules'], isEmpty);
        expect(host.writes, 0);
      },
    );
  }

  testWidgets(
    'Page inspector identifies site precedence without copying site values into page settings',
    (t) async {
      final host = _Host()
        ..extra = {
          'site': {
            'spacing': 'compact',
            'accent': '#245c90',
            'font': 'serif-headings',
          },
        }
        ..rules = {
          'shared': {'spacing': 37},
        };
      await host.open(t);
      await click(t, 'Page styles');
      expect(
        find.textContaining('hug.site sets Spacing to 10 px'),
        findsOneWidget,
      );
      expect(
        find.textContaining('hug.site sets Accent to #245c90'),
        findsOneWidget,
      );
      expect(
        find.textContaining('hug.site sets headings to serif'),
        findsOneWidget,
      );
      await tap(t, find.byTooltip('Reset spacing'));
      expect(
        find.text('Inherits 24 px from desk/app.py · Shared'),
        findsOneWidget,
      );
      expect(
        find.textContaining('hug.site sets Spacing to 10 px'),
        findsOneWidget,
      );
      await click(t, 'Compare page sizes');
      await tap(t, find.byTooltip('Preview 2 style sources'));
      expect(find.text('Spacing · 10 px'), findsOneWidget);
      expect(
        find.text('Inherits 24 px from desk/app.py · shared'),
        findsOneWidget,
      );
      await click(t, 'Close');
      await tap(t, find.byTooltip('Close page preview'));
      await click(t, 'Review styles');
      expect(host.calls.last['rules'], isEmpty);
      expect(host.writes, 0);
    },
  );

  testWidgets(
    'Protected page draft compares only the page layer and reviews each save and inverse',
    (t) async {
      final host = _Host();
      await host.open(t);
      await click(t, 'Page styles');
      expect(find.text('Inherits 110% from project · Shared'), findsOneWidget);
      expect(
        find.text('Inherits 24 px from desk/app.py · Shared'),
        findsOneWidget,
      );
      await tap(t, find.byKey(const ValueKey('style:scale')));
      await tap(t, find.text('125%').last);
      await click(t, 'Compare page sizes');
      expect(find.text('Fictional desk'), findsNWidgets(2));
      await tap(t, find.byTooltip('Preview 2 style sources'));
      expect(find.text('Text size · 125%'), findsOneWidget);
      expect(find.text('desk/app.py:home · shared'), findsOneWidget);
      expect(find.text('Inherits 110% from project · shared'), findsOneWidget);
      await click(t, 'Close');
      await tap(t, find.byTooltip('Close page preview'));
      expect(host.calls.map((m) => m['op']), ['actors', 'open']);
      await click(t, 'Review styles');
      const rules = {
        'shared': {'scale': 125},
      };
      const edit = {
        'op': 'page_style',
        'target': 3,
        'layout_revision': 'styles0',
        'revision': 'source',
        'rules': rules,
      };
      expect(host.calls.last, edit);
      await click(t, 'Back');
      expect(host.writes, 0);
      await click(t, 'Review styles');
      await approve(t);
      expect(host.calls[host.calls.length - 3], {
        ...edit,
        'digest': 'plan0',
        'acknowledged': true,
      });
      expect(host.rules, rules);
      for (final action in ['Undo', 'Redo']) {
        await click(t, action);
        final inverse = {
          'op': 'page_style_undo',
          'target': 3,
          'reverse': 'undo${host.writes}',
        };
        expect(host.calls.last, inverse);
        final digest = 'plan${host.writes}';
        await approve(t);
        expect(host.calls[host.calls.length - 3], {
          ...inverse,
          'digest': digest,
          'acknowledged': true,
        });
        expect(host.rules, action == 'Undo' ? isEmpty : equals(rules));
      }
      await click(t, 'Page styles');
      await click(t, 'Reset page styles');
      expect(find.text('Inherits 110% from project · Shared'), findsOneWidget);
      await click(t, 'Review styles');
      expect(host.calls.last, {
        ...edit,
        'layout_revision': 'styles3',
        'rules': <String, dynamic>{},
      });
      host.stale = true;
      await approve(t);
      expect(find.textContaining('Layout changed on disk.'), findsOneWidget);
      expect(host.writes, 3);
      expect(host.rules, rules);
      expect(find.text('Inherits 110% from project · Shared'), findsOneWidget);
    },
  );

  for (final blocked in ['revision', 'mismatch', 'invalid', 'module']) {
    testWidgets('No style edit on $blocked page appearance', (t) async {
      final host = _Host();
      if (blocked == 'revision') host.extra = {'layout_revision': null};
      if (blocked == 'mismatch') host.scope = 'desk/app.py:other';
      if (blocked == 'module') host.extra = {'settings': 'other.py'};
      if (blocked == 'invalid')
        host.extra = {'appearance_error': 'Unavailable'};
      await host.open(t);
      expect(find.text('Compare page sizes'), findsOneWidget);
      expect(find.text('Page styles'), findsNothing);
    });
  }
}
