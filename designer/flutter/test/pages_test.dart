import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _writer = {
  'name': 'create_post',
  'file': 'posts.py',
  'target': 0,
  'surfaces': [],
  'fields': ['email', 'text'],
  'success_inputs': ['email', 'text'],
};
const _reader = {
  'name': 'recent_posts',
  'file': 'posts.py',
  'target': 1,
  'surfaces': [],
  'fields': ['cursor', 'limit'],
  'table_columns': ['text', 'created'],
};
const _page = {
  'name': 'home',
  'file': 'app.py',
  'target': 4,
  'surfaces': ['page'],
};
const _site = {'name': 'home', 'route': '/', 'guarded': false};
const _doc = {
  'revision': 'r1',
  'name': 'home',
  'settings': 'app.py',
  'site_routes': [_site],
  'success_inputs': {
    '0.1': ['email', 'text'],
  },
  'page': {
    'name': 'home',
    'route': '/',
    'root': {
      'kind': 'column',
      'children': [
        {
          'kind': 'heading',
          'properties': {
            'text': {'value': 'Community board'},
          },
        },
        {
          'kind': 'form',
          'target': 'create_post',
          'fields': ['email', 'text'],
          'binding': 'create_post_form',
          'preview_inputs': [
            {
              'name': 'email',
              'control': 'email',
              'required': true,
              'choices': [],
            },
            {
              'name': 'text',
              'control': 'text',
              'required': true,
              'choices': [],
            },
          ],
          'properties': {
            'button': {'value': 'Post'},
            'clear_on_success': {'value': 'text'},
            'focus_on_success': {'value': 'text'},
          },
        },
        {
          'kind': 'table',
          'target': 'recent_posts',
          'fields': ['created', 'text'],
          'properties': {
            'page_size': {'value': '20'},
            'refresh_on': {'value': 'create_post_form.success'},
          },
        },
      ],
    },
  },
};
const _review = {
  'digest': 'checked',
  'diff': '--- app.py\n+++ app.py\n+    composer = hug.form(create_post)',
  'review': ['No access provider is attached.', 'Check the writer.'],
  'settings': 'app.py',
};
const _project = {
  'can_create': true,
  'actors': [],
  'targets': [_writer, _reader, _page],
};
const _ack = 'I reviewed the Python, access and effects.';

Finder _control(String label) => find.byWidgetPredicate(
  (w) => w is TextField && w.decoration?.labelText == label,
);
Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.pumpAndSettle();
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _click(WidgetTester t, String text) => _tap(t, find.text(text));
Future<void> _pick(WidgetTester t, String label, String choice) async {
  await _click(t, label);
  await _tap(t, find.text(choice).last);
}

Future<void> _open(
  WidgetTester t,
  Request request, {
  Data? sketchRoot,
  int? target = 4,
  ValueChanged<bool?>? done,
  ValueChanged<int>? onSelected,
}) async {
  await t.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () async {
              final wrote = await editPages(
                context,
                request,
                _project,
                target: target,
                sketchRoot: sketchRoot,
                onSelected: onSelected,
              );
              done?.call(wrote);
            },
            child: const Text('Start'),
          ),
        ),
      ),
    ),
  );
  await _click(t, 'Start');
}

Future<void> _save(WidgetTester t) async {
  final button = find.widgetWithText(FilledButton, 'Save changes');
  expect(t.widget<FilledButton>(button).onPressed, isNull);
  await _click(t, _ack);
  await _click(t, 'Save changes');
}

void main() {
  test('Field captions follow runtime segment titles including numeric word boundaries', () {
    expect(defaultFieldLabel('task.project_id'), 'Task · Project Id');
    expect(defaultFieldLabel('item2code'), 'Item2Code');
    expect(defaultFieldLabel('project'), 'Project');
  });
  final catalog = {
    ..._project,
    'targets': [
      {..._writer, 'has_private_input': false},
      {..._reader, 'has_private_input': false},
      _page,
    ],
  };
  testWidgets(
    'Linked form and table keep roles together through edits and page removal',
    (t) async {
      final calls = <Data>[];
      await _open(t, (msg) async {
        calls.add(msg);
        return msg['op'] == 'actors' ? catalog : _review;
      }, target: null);
      await t.enterText(_control('Page heading'), 'Board');
      await _pick(t, 'Form action', 'create_post · posts.py');
      await t.enterText(_control('Button caption'), 'Send');
      await _click(t, 'Clear text');
      await _pick(t, 'Focus after success', 'text');
      await _pick(t, 'Table reader', 'recent_posts · posts.py');
      await _tap(t, find.widgetWithText(FilterChip, 'created'));
      await t.enterText(_control('Rows per page'), '12');
      await _click(t, 'Add linked page');
      await t.enterText(_control('Destination title'), 'Posts');
      await _click(t, 'Move table · recent_posts');
      expect(find.text('Refresh table after success'), findsNothing);
      expect(
        find.textContaining('same page to enable refresh'),
        findsOneWidget,
      );
      await _click(t, 'Move form · create_post');
      await _click(t, 'Refresh table after success');
      expect(find.text('Move table · recent_posts'), findsNothing);
      await _click(t, 'Move connected form and table');
      expect(find.text('Columns · created'), findsNothing);
      await _click(t, 'Move connected form and table');
      await t.enterText(_control('Introduction'), 'Welcome');
      await t.pumpAndSettle();
      expect(find.text('Columns · created'), findsOneWidget);
      expect(
        find.text('Refresh after create_post_form.success'),
        findsOneWidget,
      );
      expect(
        t
            .widget<FilledButton>(find.widgetWithText(FilledButton, 'Send'))
            .onPressed,
        isNull,
      );
      expect(calls, [
        {'op': 'actors'},
      ]);
      await _click(t, 'Review Python');
      final req = calls.last;
      expect(req['include_controls'], true);
      expect(req['intent']['root']['children'], hasLength(2));
      final moved = req['siblings'].single['root']['children'] as List;
      expect(moved, hasLength(3));
      expect(moved[1]['button'], 'Send');
      expect(moved[1]['focus_on_success'], 'text');
      expect(moved[1]['clear_on_success'], ['text']);
      expect(moved[2]['columns'], ['created']);
      expect(moved[2]['refresh_on'], moved[1]['binding']);
      expect(moved[2]['page_size'], 12);
      await _click(t, 'Back');
      await _click(t, 'Remove destination');
      await _click(t, 'Discard page');
      await _click(t, 'Review Python');
      expect(calls.last.containsKey('siblings'), false);
      expect(calls.last.containsKey('include_controls'), false);
      expect(calls.last['intent']['root']['children'].skip(2), moved.skip(1));
    },
  );
  testWidgets(
    'Linked sketch identifies moved form and avoids occupied filename',
    (t) async {
      const form = {
        'kind': 'form',
        'target': {'path': 'posts.py', 'name': 'create_post'},
        'binding': 'write_form',
        'button': null,
        'clear_on_success': [],
        'focus_on_success': null,
      };
      final calls = <Data>[];
      await _open(
        t,
        (msg) async {
          calls.add(msg);
          return msg['op'] == 'actors' ? catalog : _review;
        },
        target: null,
        sketchRoot: const {
          'kind': 'column',
          'children': [
            {'kind': 'heading', 'level': 1, 'text': 'Board'},
            form,
          ],
        },
      );
      await _click(t, 'Add linked page');
      await t.enterText(_control('Destination title'), 'Make post');
      await _click(t, 'Item 2 · form · create_post');
      expect(find.text('Inputs · email, text'), findsOneWidget);
      expect(calls, [
        {'op': 'actors'},
      ]);
      await _click(t, 'Review Python');
      expect(calls.last['include_controls'], true);
      expect(calls.last['intent']['path'], 'pages.py');
      expect(calls.last['siblings'].single['root']['children'].last, form);
    },
  );
  testWidgets(
    'Replace mapped controls after reviewing resets without moving either slot',
    (t) async {
      final calls = <Data>[];
      final data = {
        ...catalog,
        'targets': [
          ...(catalog['targets'] as List),
          {
            ..._writer,
            'name': 'save_note',
            'target': 5,
            'has_private_input': false,
          },
          {
            ..._reader,
            'name': 'notes',
            'target': 6,
            'has_private_input': false,
          },
        ],
      };
      await _open(t, (msg) async {
        calls.add(msg);
        return msg['op'] == 'actors' ? data : _review;
      }, target: null);
      await t.enterText(_control('Page heading'), 'Board');
      await _pick(t, 'Form action', 'create_post · posts.py');
      await t.enterText(_control('Button caption'), 'Send');
      await _click(t, 'Clear text');
      await _pick(t, 'Table reader', 'recent_posts · posts.py');
      await _tap(t, find.widgetWithText(FilterChip, 'created'));
      await t.enterText(_control('Rows per page'), '12');
      await _click(t, 'Refresh table after success');
      await _click(t, 'Add linked page');
      await t.enterText(_control('Destination title'), 'Posts');
      await _click(t, 'Move connected form and table');
      await _pick(t, 'Form action', 'save_note · posts.py');
      expect(
        find.textContaining(
          'button caption, fields to clear, refresh after success',
        ),
        findsOneWidget,
      );
      await _click(t, 'Keep form');
      expect(find.text('create_post · posts.py'), findsOneWidget);
      expect(find.text('Move connected form and table'), findsOneWidget);
      await _pick(t, 'Table reader', 'No table');
      expect(
        find.textContaining(
          'column choices, rows per page, refresh after success',
        ),
        findsOneWidget,
      );
      await _click(t, 'Keep table');
      expect(find.text('recent_posts · posts.py'), findsOneWidget);
      await _click(t, 'Review Python');
      final original = calls.last['siblings'].single['root']['children'];
      expect(original[1]['button'], 'Send');
      expect(original[2]['page_size'], 12);
      expect(original[2]['refresh_on'], 'create_post_form');
      await _click(t, 'Back');
      await _pick(t, 'Form action', 'save_note · posts.py');
      await _click(t, 'Replace form');
      expect(find.text('Refresh after create_post_form.success'), findsNothing);
      expect(find.text('Rows per page · 12'), findsOneWidget);
      await _pick(t, 'Table reader', 'notes · posts.py');
      await _click(t, 'Replace table');
      await _tap(t, find.widgetWithText(FilterChip, 'text'));
      await _click(t, 'Review Python');
      final next = calls.last['siblings'].single['root']['children'];
      expect(next[1]['target']['name'], 'save_note');
      expect(next[1]['button'], isNull);
      expect(next[1]['clear_on_success'], isEmpty);
      expect(next[2]['target']['name'], 'notes');
      expect(next[2]['columns'], ['text']);
      expect(next[2]['page_size'], 20);
      expect(next[2]['refresh_on'], isNull);
    },
  );
  testWidgets('No linked draft for private sibling controls', (t) async {
    await _open(
      t,
      (msg) async => {
        ...catalog,
        'targets': [
          {..._writer, 'has_private_input': true},
        ],
      },
      target: null,
    );
    await _pick(t, 'Form action', 'create_post · posts.py');
    expect(find.text('Add linked page'), findsNothing);
    expect(find.textContaining('require public functions'), findsOneWidget);
    await _pick(t, 'Form action', 'No form');
    expect(find.text('Add linked page'), findsOneWidget);
  });

  testWidgets(
    'Authored page follows each viewport and reports inherited and site appearance',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1510, 1030);
      addTearDown(t.view.reset);
      final calls = <String>[];
      await _open(t, (message) async {
        calls.add(message['op']);
        if (message['op'] == 'actors') return _project;
        return {
          ..._doc,
          'appearance': <Data>[
            {
              'scope': 'project',
              'rules': {
                'shared': {'scale': 100, 'font': 'mono'},
              },
            },
            {
              'scope': 'app.py:home',
              'rules': {
                'native+narrow+ios': {'scale': 150},
              },
            },
          ],
          'site': {
            'font': 'serif-headings',
            'navigation': [
              ['Home', '/'],
            ],
          },
        };
      });
      await _click(t, 'Compare page sizes');
      List<Text> titles() =>
          t.widgetList<Text>(find.text('Community board')).toList();
      final base = titles().first.style!.fontSize!;
      expect(titles().last.style!.fontSize, closeTo(base * 1.5, 0.01));
      expect(
        titles().every((title) => title.style?.fontFamily == 'serif'),
        isTrue,
      );
      await _tap(t, find.byTooltip('Preview 2 style sources'));
      expect(find.text('Text size · 150%'), findsOneWidget);
      expect(find.text('app.py:home · native+narrow+ios'), findsOneWidget);
      expect(find.text('Inherits 100% from project · shared'), findsOneWidget);
      expect(find.text('Heading font · serif · hug.site'), findsOneWidget);
      await _click(t, 'Close');
      await _tap(t, find.byTooltip('Preview 2 renderer'));
      await t.tapAt(t.getCenter(find.text('Web').last));
      await t.pumpAndSettle();
      expect(titles().map((title) => title.style!.fontSize), [base, base]);
      expect(calls, ['actors', 'open']);
    },
  );

  testWidgets(
    'Unreadable appearance warns without claiming automatic styling',
    (t) async {
      await _open(t, (message) async {
        if (message['op'] == 'actors') return _project;
        return {..._doc, 'appearance_error': 'Check hug.layout.toml.'};
      });
      await _click(t, 'Compare page sizes');
      expect(find.text('Check hug.layout.toml.'), findsOneWidget);
      expect(find.byTooltip('Preview 2 style sources'), findsNothing);
    },
  );
  testWidgets(
    'Compare an unsaved page on two screens without running a reader or losing the draft',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1510, 1030);
      addTearDown(t.view.reset);
      final calls = <String>[];
      await _open(t, (message) async {
        calls.add(message['op']);
        if (message['op'] == 'actors') return _project;
        return {
          ..._doc,
          'site': {
            'font': 'serif-headings',
            'spacing': 'spacious',
            'navigation': [
              ['Home', '/'],
            ],
          },
        };
      });
      await _click(t, 'Edit button');
      await t.enterText(_control('Button caption'), 'Draft only');
      await _click(t, 'Compare page sizes');
      expect(find.text('Community board'), findsNWidgets(2));
      expect(find.text('Draft only'), findsNWidgets(2));
      expect(find.text('Home'), findsNWidgets(2));
      expect(find.text('Example 1'), findsNWidgets(4));
      final titles = t.widgetList<Text>(find.text('Community board'));
      expect(
        titles.every((title) => title.style?.fontFamily == 'serif'),
        isTrue,
      );
      expect(
        t.widgetList<HugForm>(find.byType(HugForm)).every((form) => form.inert),
        isTrue,
      );
      await _tap(t, find.byTooltip('Close page preview'));
      expect(
        t.widget<TextField>(_control('Button caption')).controller!.text,
        'Draft only',
      );
      expect(calls, ['actors', 'open']);
    },
  );

  for (final level in [false, true]) {
    for (final reset in [false, true]) {
      testWidgets('Set display level=$level reset=$reset', (t) async {
        final root = (_doc['page'] as Data)['root'] as Data;
        final layers = List<Data>.of(root['children'] as List<Data>);
        final index = level ? 0 : 1;
        final property = level ? 'level' : 'button';
        layers[index] = {
          ...layers[index],
          'properties': {
            ...layers[index]['properties'] as Data,
            if (reset) property: {'value': level ? '3' : 'Post'},
          }..removeWhere((key, _) => !reset && key == property),
        };
        final messages = <Data>[];
        await _open(t, (msg) async {
          messages.add(msg);
          if (msg['op'] == 'actors') return _project;
          if (msg['op'] == 'open')
            return {
              ..._doc,
              'page': {
                ..._doc['page'] as Data,
                'root': {...root, 'children': layers},
              },
            };
          return _review;
        });
        await _click(
          t,
          level
              ? 'Heading level'
              : reset
              ? 'Edit button'
              : 'Add button caption',
        );
        if (reset) {
          await _click(
            t,
            level
                ? 'Use default level · 1'
                : 'Use default caption · Create Post',
          );
        } else if (level) {
          await _pick(t, 'Level', 'Level 3');
        } else {
          expect(
            t.widget<TextField>(_control('Button caption')).controller!.text,
            'Create Post',
          );
          await t.enterText(_control('Button caption'), 'Publish');
        }
        await _click(t, 'Review Python');
        expect(messages.last, {
          'op': 'manage',
          'target': 4,
          'revision': 'r1',
          'mode': 'review',
          'operation': {
            'kind': 'set_display',
            'path': [index],
            'property': property,
            'value': reset
                ? null
                : level
                ? '3'
                : 'Publish',
          },
        });
      });
    }
  }

  testWidgets(
    'Follow precise repeated placements by keyboard without running or editing',
    (t) async {
      final calls = <Data>[];
      final root = (_doc['page'] as Data)['root'] as Data;
      final layers = List<Data>.of(root['children'] as List<Data>);
      final first = layers[1];
      final second = {...first, 'binding': 'revision'};
      final table = layers[2];
      final nested = {
        'kind': 'column',
        'children': [
          second,
          {
            ...table,
            'properties': {
              'refresh_on': {
                'value': 'create_post_form.success, revision.success',
              },
            },
            'row_edit': {
              'form': 'revision',
              'identity': 'entry',
              'revision': 'revision',
              'fields': {'text': 'text'},
            },
          },
          {
            ...table,
            'properties': {
              'invalidate_on': {'value': 'revision.success'},
            },
          },
        ],
      };
      await _open(t, (msg) async {
        calls.add(msg);
        if (msg['op'] == 'actors') return _project;
        return {
          ..._doc,
          'page': {
            'root': {
              ...root,
              'children': [...layers, nested],
            },
          },
        };
      });
      expect(find.text('Show form revision · 0.3.0'), findsNWidgets(2));
      expect(find.text('Show table recent_posts · 0.3.1'), findsNWidgets(2));
      final link = find.text('Show table recent_posts · 0.3.1').first;
      await t.ensureVisible(link);
      Focus.of(t.element(link)).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      void landed(String name) {
        final title = find.text(name);
        expect(Focus.of(t.element(title)).hasPrimaryFocus, isTrue);
        expect(title.hitTestable(), findsOneWidget);
      }

      landed('table recent_posts · 0.3.1');
      await _tap(t, find.text('Show form revision · 0.3.0').first);
      landed('form revision · 0.3.0');
      await _click(t, 'Show table recent_posts · 0.3.2');
      landed('table recent_posts · 0.3.2');
      expect(calls.map((c) => c['op']), ['actors', 'open']);
    },
  );

  for (final kind in ['success', 'link']) {
    testWidgets('Follow a $kind connection to a page and back without Run', (
      t,
    ) async {
      final calls = <Data>[];
      var changed = false;
      const routes = [
        _site,
        {'route': '/done', 'guarded': false, 'name': 'done'},
      ];
      const title = 'Design done · /done';
      final source = kind == 'link' ? 'link /done · 0.1' : 'form save · 0.1';
      await _open(t, (message) async {
        calls.add(message);
        if (message['op'] == 'actors')
          return {
            ..._project,
            'targets': [
              _page,
              {..._page, 'target': 5, 'name': 'done'},
              {..._page, 'target': 7, 'name': 'done', 'file': 'other.py'},
            ],
          };
        if (message['target'] == 5)
          return {
            ..._doc,
            'name': 'done',
            'site_routes': routes,
            'incoming_navigation': [
              {'name': 'home', 'node': '0.1', 'kind': kind, 'route': '/'},
            ],
            'page': {
              'name': 'done',
              'route': '/done',
              'root': {
                'kind': 'text',
                'properties': {
                  'text': {'value': 'Finished'},
                },
              },
            },
          };
        return {
          ..._doc,
          'site_routes': routes,
          'page': {
            'name': 'home',
            'route': '/',
            'root': {
              'kind': 'column',
              'children': [
                {
                  'kind': 'text',
                  'properties': {
                    'text': {'value': 'Intro'},
                  },
                },
                if (kind == 'link')
                  {
                    'kind': 'link',
                    'properties': {
                      'label': {'value': 'Next'},
                      'path': {'value': changed ? '/other' : '/done'},
                    },
                  }
                else
                  {
                    'kind': 'form',
                    'target': 'save',
                    'fields': ['name'],
                    'properties': {
                      'navigate_on_success': {
                        'value': changed ? '/other' : '/done',
                      },
                    },
                  },
              ],
            },
          },
        };
      });
      expect(find.bySemanticsLabel('Copy to… · 0.1'), findsOneWidget);
      await _click(t, title);
      final back = 'Show $kind from home · 0.1';
      await _click(t, back);
      expect(Focus.of(t.element(find.text(source))).hasPrimaryFocus, isTrue);
      expect(find.text(source).hitTestable(), findsOneWidget);
      await _click(t, title);
      changed = true;
      await _click(t, back);
      expect(find.textContaining('connection changed on disk'), findsOneWidget);
      expect(find.text(title), findsNothing);
      expect(calls.where((c) => c['op'] != 'actors'), [
        for (final id in [4, 5, 4, 5, 4]) {'op': 'open', 'target': id},
      ]);
    });
  }

  testWidgets('Do not guess a target for ambiguous bindings', (t) async {
    final root = (_doc['page'] as Data)['root'] as Data;
    final layers = List<Data>.of(root['children'] as List<Data>);
    await _open(
      t,
      (msg) async => msg['op'] == 'actors'
          ? _project
          : {
              ..._doc,
              'page': {
                'root': {
                  ...root,
                  'children': [
                    ...layers,
                    {...layers[1]},
                  ],
                },
              },
            },
    );
    expect(find.textContaining('Show form '), findsNothing);
    expect(find.textContaining('Show table '), findsNothing);
  });

  testWidgets(
    'Project from a narrow page respects drafts and refreshed target IDs',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(348, 860);
      addTearDown(t.view.resetDevicePixelRatio);
      addTearDown(t.view.resetPhysicalSize);
      final selected = <int>[];
      var present = true;
      Future<Data> call(Data message) async {
        switch (message['op']) {
          case 'actors':
            return {
              ..._project,
              'targets': [if (present) _writer, _reader, _page],
            };
          case 'open':
            expect(message['target'], 4);
            return _doc;
          default:
            throw StateError('Unexpected request $message');
        }
      }

      await _open(t, call, target: null, onSelected: selected.add);
      expect(
        t.getTopLeft(find.text('Project')).dy,
        greaterThan(t.getBottomLeft(find.text('Open page')).dy),
      );
      await t.enterText(_control('Page heading'), 'Keep this title');
      await _click(t, 'Project');
      await _click(t, 'Keep editing');
      expect(
        t.widget<TextField>(_control('Page heading')).controller!.text,
        'Keep this title',
      );
      expect(find.text('Project overview'), findsNothing);
      await _click(t, 'Project');
      await _click(t, 'Discard');
      await _click(t, 'home');
      expect(find.text('Community board'), findsOneWidget);
      await _click(t, 'Project');
      await _tap(t, find.byTooltip('Close'));
      expect(find.text('Community board'), findsOneWidget);
      await _click(t, 'Project');
      present = false;
      await _click(t, 'create_post');
      expect(selected, isEmpty);
      expect(find.textContaining('no longer visible'), findsOneWidget);
      await _click(t, 'Project');
      await _click(t, 'recent_posts');
      expect(selected, [1]);
      expect(find.text('Start'), findsOneWidget);
    },
  );

  testWidgets('A typed board, a review, a save and a separate undo and redo', (
    t,
  ) async {
    final calls = <Data>[];
    final results = <bool?>[];
    var exists = false;
    Future<Data> call(Data data) async {
      calls.add(data);
      switch (data['op']) {
        case 'actors':
          return {
            ..._project,
            'targets': [_writer, _reader, if (exists) _page],
          };
        case 'create':
          if (data['mode'] == 'review')
            return {..._review, 'page': _doc['page']};
          exists = true;
          return {'target': 4};
        case 'history':
          if (data['digest'] == null)
            return {..._review, 'target': 4, 'removing': exists};
          exists = !exists;
          return {'removed': !exists, 'target': 4};
        case 'open':
          return _doc;
      }
      throw StateError('Unexpected operation');
    }

    await _open(t, call, target: null, done: results.add);
    await t.enterText(_control('Page heading'), 'Community board');
    await _pick(t, 'Form action', 'create_post · posts.py');
    await t.enterText(_control('Button caption'), 'Post');
    await _click(t, 'Clear text');
    await _pick(t, 'Focus after success', 'text');
    await _pick(t, 'Table reader', 'recent_posts · posts.py');
    await _tap(t, find.widgetWithText(FilterChip, 'created'));
    await _tap(t, find.widgetWithText(FilterChip, 'text'));
    await _click(t, 'Refresh table after success');
    // Selecting the same functions again must keep their configured options.
    await _pick(t, 'Form action', 'create_post · posts.py');
    await _pick(t, 'Table reader', 'recent_posts · posts.py');
    expect(calls, [
      {'op': 'actors'},
    ]);
    await _click(t, 'Review Python');
    final review = calls.last;
    expect(review['mode'], 'review');
    expect(review['intent'], {
      'kind': 'create_page',
      'name': 'home',
      'path': 'app.py',
      'route': '/',
      'root': {
        'kind': 'column',
        'children': [
          {'kind': 'heading', 'level': 1, 'text': 'Community board'},
          {
            'kind': 'form',
            'binding': 'create_post_form',
            'button': 'Post',
            'target': {'name': 'create_post', 'path': 'posts.py'},
            'clear_on_success': ['text'],
            'focus_on_success': 'text',
          },
          {
            'kind': 'table',
            'target': {'name': 'recent_posts', 'path': 'posts.py'},
            'columns': ['created', 'text'],
            'page_size': 20,
            'refresh_every': null,
            'refresh_on': 'create_post_form',
          },
        ],
      },
    });
    expect(find.text(_review['diff'] as String), findsOneWidget);
    expect(
      find.bySemanticsLabel(RegExp(r'composer = hug.form')),
      findsOneWidget,
    );
    expect(find.text('No access provider is attached.'), findsOneWidget);
    await _click(t, 'Preview home');
    expect(t.widget<HugForm>(find.byType(HugForm)).inert, isTrue);
    await _click(t, 'Back');
    expect(
      t.widget<TextField>(_control('Page heading')).controller!.text,
      'Community board',
    );
    expect(exists, isFalse);
    await _click(t, 'Review Python');
    await _save(t);
    expect(calls.where((d) => d['mode'] == 'save').single, {
      ...review,
      'mode': 'save',
      'digest': 'checked',
      'acknowledged': true,
    });
    expect(find.text('Refresh after create_post_form.success'), findsOneWidget);
    await _click(t, 'Undo');
    expect(calls.last, {'op': 'history', 'target': 4});
    await _save(t);
    expect(exists, isFalse);
    await _click(t, 'Redo');
    await _save(t);
    expect(exists, isTrue);
    await _tap(t, find.byTooltip('Close pages'));
    expect(results, [true]);
  });

  for (final blocked in [false, true]) {
    testWidgets(
      'Source form offers only a free table, stale notice = $blocked',
      (t) async {
        final calls = <Data>[];
        final root = (_doc['page'] as Data)['root'] as Data;
        final layers = List<Data>.of(root['children'] as List<Data>);
        layers[2] = {
          ...layers[2],
          'properties': {
            if (blocked) 'invalidate_on': {'value': 'create_post_form.success'},
          },
        };
        final doc = {
          ..._doc,
          'page': {
            ..._doc['page'] as Data,
            'root': {...root, 'children': layers},
          },
        };
        await _open(t, (msg) async {
          calls.add(msg);
          if (msg['op'] == 'actors') return _project;
          if (msg['op'] == 'open') return doc;
          return _review;
        });
        if (blocked) {
          expect(find.text('Connect a table…'), findsNothing);
          expect(find.text('Connect form'), findsNothing);
          expect(find.textContaining('stale without reading'), findsOneWidget);
          return;
        }
        await _click(t, 'Connect a table…');
        await _click(t, 'recent_posts · 0.2');
        await _click(t, 'Review Python');
        expect(calls.last['operation'], {
          'kind': 'connect',
          'path': [2],
          'binding': 'create_post_form',
        });
        expect(calls.last['mode'], 'review');
      },
    );
  }

  for (final mode in ['append', 'stale', 'disconnect', 'peer', 'unknown']) {
    testWidgets('Table events preserve existing writers · $mode', (t) async {
      final root = (_doc['page'] as Data)['root'] as Data;
      final layers = List<Data>.of(root['children'] as List<Data>);
      final table = layers.removeLast();
      final doc = {
        ..._doc,
        'page': {
          ..._doc['page'] as Data,
          'root': {
            ...root,
            'children': [
              ...layers,
              for (final name in ['finish', 'third'])
                {
                  'kind': 'form',
                  'binding': name,
                  'target': name,
                  'fields': ['text'],
                },
              {
                ...table,
                'properties': {
                  'refresh_on': {
                    'value': mode == 'unknown'
                        ? 'missing.success'
                        : 'finish.success, create_post_form.success',
                  },
                  'refresh_every': {'value': '30'},
                  if (mode == 'peer') 'notify_peers': {'value': 'staff'},
                },
              },
            ],
          },
        },
      };
      final calls = <Data>[];
      await _open(t, (msg) async {
        calls.add(msg);
        if (msg['op'] == 'actors') return _project;
        if (msg['op'] == 'open') return doc;
        return _review;
      });
      if (mode == 'peer' || mode == 'unknown') {
        expect(find.text('Table events'), findsNothing);
        expect(find.text('Connect a table…'), findsNothing);
        expect(find.textContaining('Edit refresh of'), findsNothing);
        return;
      }
      if (mode == 'append') {
        await _click(t, 'Connect a table…');
        await _click(t, 'recent_posts · 0.4');
      } else {
        await _click(t, 'Table events');
        expect(
          find.text('Polling continues every 30 seconds.'),
          findsOneWidget,
        );
        if (mode == 'stale') {
          await _click(t, 'Mark stale');
          await _click(t, 'Review Python');
          expect(
            find.textContaining('Choose one form to mark'),
            findsOneWidget,
          );
          expect(calls.where((v) => v['op'] == 'manage'), isEmpty);
          await _pick(t, 'Mark stale after', 'finish.success');
        } else {
          await _click(t, 'Disconnect');
        }
      }
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'set_table_events',
        'path': [4],
        'refresh': mode == 'append'
            ? ['finish', 'create_post_form', 'third']
            : [],
        'invalidate': mode == 'stale' ? 'finish' : null,
      });
    });
  }

  testWidgets('Guarded section keeps event text without unverifiable actions', (
    t,
  ) async {
    final root = (_doc['page'] as Data)['root'] as Data;
    final doc = {
      ..._doc,
      'actor': {'name': 'identify', 'path': 'auth.py', 'line': 2},
      'page': {
        ..._doc['page'] as Data,
        'root': {
          ...root,
          'children': [
            ...root['children'],
            {'kind': 'section'},
          ],
        },
      },
    };
    await _open(t, (msg) async => msg['op'] == 'actors' ? _project : doc);
    expect(find.text('Connect form'), findsNothing);
    expect(find.text('Edit refresh of recent_posts · 0.2'), findsNothing);
    expect(
      find.text('On success · Read recent_posts · 0.2 again'),
      findsOneWidget,
    );
    expect(
      find.textContaining('Edit table connections in Python'),
      findsOneWidget,
    );
  });
  testWidgets('Connection review survives conflict and keeps fresh consent', (
    t,
  ) async {
    final calls = <Data>[];
    Future<Data> call(Data data) async {
      calls.add(data);
      if (data['op'] == 'actors') return _project;
      if (data['op'] == 'open') return _doc;
      if (data['mode'] == 'save')
        throw const FormatException('Source changed. Reopen the page.');
      return _review;
    }

    await _open(t, call);
    expect(find.text('Connect form'), findsOneWidget);
    await _click(t, 'Edit refresh of recent_posts · 0.2');
    expect(find.text('Table · recent_posts · 0.2'), findsOneWidget);
    await _pick(t, 'Refresh after', 'No connection');
    await _click(t, 'Review Python');
    expect(calls.last, {
      'op': 'manage',
      'target': 4,
      'revision': 'r1',
      'mode': 'review',
      'operation': {
        'kind': 'connect',
        'path': [2],
        'binding': null,
      },
    });
    await _save(t);
    expect(find.textContaining('Source changed.'), findsOneWidget);
    expect(find.text('No connection'), findsOneWidget);
    await _tap(t, find.byTooltip('Reload from disk'));
    await _click(t, 'Keep editing');
    expect(calls.where((d) => d['mode'] == 'save'), hasLength(1));
    await _click(t, 'Review Python');
    expect(
      t
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Save changes'),
          )
          .onPressed,
      isNull,
    );
    await _click(t, 'Back');
    await _tap(t, find.byTooltip('Reload from disk'));
    await _click(t, 'Discard');
    expect(calls.last, {'op': 'open', 'target': 4});
  });

  testWidgets(
    'Guarded text review fails closed when provider verification fails',
    (t) async {
      final calls = <Data>[];
      Future<Data> call(Data data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open')
          return {
            ..._doc,
            'readonly': 'Check access.',
            'edit_display': true,
            'actor': {'path': 'auth.py', 'name': 'identify', 'line': 5},
          };
        throw const FormatException('Access could not be verified.');
      }

      await _open(t, call);
      await _click(t, 'Edit text');
      await t.enterText(_control('Text'), 'Announcements');
      await _click(t, 'Review Python');
      expect(calls.last, {
        'op': 'manage',
        'mode': 'review',
        'target': 4,
        'revision': 'r1',
        'operation': {
          'kind': 'set_display',
          'property': 'text',
          'path': [0],
          'value': 'Announcements',
        },
      });
      expect(find.text('Access could not be verified.'), findsOneWidget);
      expect(find.text('Save changes'), findsNothing);
    },
  );

  testWidgets('Undo and redo page text use reviewed byte history', (t) async {
    final calls = <Data>[];
    await _open(t, (data) async {
      calls.add(data);
      if (data['op'] == 'actors') return _project;
      if (data['op'] == 'open') return _doc;
      if (data['mode'] == 'save')
        return {'target': 4, 'reverse': 'undo-text', 'redo': false};
      if (data['op'] == 'reverse' && data['digest'] != null)
        return {'target': 4, 'reverse': 'redo-text', 'redo': true};
      return _review;
    });
    await _click(t, 'Edit text');
    await t.enterText(_control('Text'), 'Announcements');
    await _click(t, 'Review Python');
    await _save(t);
    await _click(t, 'Undo');
    expect(calls.last, {'op': 'reverse', 'token': 'undo-text'});
    await _save(t);
    expect(calls.lastWhere((d) => d['op'] == 'reverse'), {
      'op': 'reverse',
      'token': 'undo-text',
      'digest': 'checked',
      'acknowledged': true,
    });
    await _click(t, 'Redo');
    expect(calls.last, {'op': 'reverse', 'token': 'redo-text'});
    await _click(t, 'Back');
    expect(find.text('Redo'), findsOneWidget);
  });

  testWidgets('Unknown page bodies and partial reviews cannot be saved', (
    t,
  ) async {
    await _open(
      t,
      (data) async => data['op'] == 'actors'
          ? _project
          : {
              ..._doc,
              'readonly': 'Edit this page in Python.',
              'page': {
                'name': 'home',
                'root': {'kind': 'opaque'},
              },
            },
    );
    expect(find.text('Edit this page in Python.'), findsOneWidget);
    expect(find.text('Remove'), findsNothing);
    await _tap(t, find.byTooltip('Close pages'));
    await _open(
      t,
      (data) async =>
          data['op'] == 'actors' ? _project : {..._review, 'digest': ''},
      target: null,
    );
    await _click(t, 'Review Python');
    expect(find.textContaining('No verified change'), findsOneWidget);
    expect(find.text('Save changes'), findsNothing);
  });

  testWidgets(
    'Drag a verified writer, then choose its reader using the keyboard alternative',
    (t) async {
      await t.binding.setSurfaceSize(const Size(1100, 1400));
      addTearDown(() => t.binding.setSurfaceSize(null));
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        return _project;
      }, target: null);
      await _click(t, 'Project functions');
      final writer = find.byTooltip('Use create_post · posts.py as form');
      final slot = find.text('No form');
      await t.dragFrom(
        t.getCenter(writer),
        t.getCenter(slot) - t.getCenter(writer),
      );
      await t.pumpAndSettle();
      expect(find.text('Public inputs · email, text'), findsOneWidget);
      expect(calls, hasLength(1));
      final reader = t.element(
        find.byTooltip('Use recent_posts · posts.py as table'),
      );
      var reached = false;
      for (var n = 0; n < 32 && !reached; n++) {
        await t.sendKeyEvent(LogicalKeyboardKey.tab);
        await t.pumpAndSettle();
        FocusManager.instance.primaryFocus?.context?.visitAncestorElements((
          ancestor,
        ) {
          reached = identical(ancestor, reader);
          return !reached;
        });
      }
      expect(reached, isTrue);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('Public columns'), findsOneWidget);
      await _click(t, 'Review Python');
      expect(
        find.textContaining('Choose distinct public columns'),
        findsOneWidget,
      );
      expect(calls, hasLength(1));
    },
  );

  Data copyPage({
    bool guarded = false,
    String event = 'send.success',
    Data extra = const {},
    String? notice,
    bool opaque = false,
  }) {
    const same = {
      'kind': 'text',
      'properties': {
        'text': {'value': 'Note'},
      },
    };
    return {
      ..._doc,
      if (guarded) 'actor': {'name': 'identify', 'path': 'auth.py', 'line': 2},
      'page': {
        'name': 'home',
        'route': '/',
        'root': {
          'kind': 'column',
          'children': [
            {
              'kind': 'row',
              'children': [
                {
                  'kind': 'form',
                  'target': 'create_post',
                  'binding': 'send',
                  'fields': ['text'],
                },
                {
                  'kind': 'table',
                  'target': 'recent_posts',
                  'fields': ['text'],
                  'properties': {
                    'refresh_on': {'value': event},
                    'refresh_every': {'value': '30'},
                    if (notice != null) 'notify_peers': {'value': notice},
                  },
                  ...extra,
                },
              ],
            },
            {
              'kind': 'column',
              'children': [same, same],
            },
            if (opaque) {'kind': 'opaque'},
          ],
        },
      },
    };
  }

  testWidgets(
    'Keyboard duplicates a guarded group with an internal link, reviews, then undoes',
    (t) async {
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return copyPage(guarded: true);
        if (data['mode'] == 'save') return {'target': 4, 'reverse': 'inverse'};
        return _review;
      });
      expect(find.bySemanticsLabel('Duplicate here · 0.0.1'), findsNothing);
      final action = find.bySemanticsLabel('Duplicate here · 0.0');
      await t.ensureVisible(action);
      Focus.of(
        t.element(
          find.byWidgetPredicate(
            (w) => w is Text && w.semanticsLabel == 'Duplicate here · 0.0',
          ),
        ),
      ).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('Duplicate component'), findsOneWidget);
      expect(find.textContaining('same identity provider'), findsOneWidget);
      expect(find.textContaining('adds a read'), findsOneWidget);
      expect(find.textContaining('polls every 30 seconds'), findsOneWidget);
      expect(
        find.textContaining('refresh after the copied send'),
        findsOneWidget,
      );
      expect(calls.map((c) => c['op']), ['actors', 'open']);
      await _click(t, 'Review Python');
      const copy = {
        'kind': 'copy_component',
        'path': [0],
        'parent': [],
        'index': 1,
      };
      expect(calls.last['operation'], copy);
      await _save(t);
      final saved = calls.firstWhere((c) => c['mode'] == 'save');
      expect(saved['operation'], copy);
      expect(saved['acknowledged'], true);
      await _click(t, 'Undo');
      expect(calls.last, {'op': 'reverse', 'token': 'inverse'});
    },
  );

  testWidgets(
    'Copy to offers adjacent gaps and unique names for equal siblings',
    (t) async {
      await t.binding.setSurfaceSize(const Size(380, 740));
      addTearDown(() => t.binding.setSurfaceSize(null));
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return copyPage();
        return _review;
      });
      await _tap(t, find.bySemanticsLabel('Copy to… · 0.0'));
      await _click(t, 'Review Python');
      expect(find.text('Choose where to copy this component.'), findsOneWidget);
      expect(calls, hasLength(2));
      await _click(t, 'Copy to');
      expect(find.text('column 0 · Before row').last, findsOneWidget);
      expect(find.text('column 0 · Before column').last, findsOneWidget);
      expect(find.text('row 0.0 · At end'), findsNothing);
      await _tap(t, find.text('column 0.1 · Before text · Note · 0.1.1').last);
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'copy_component',
        'path': [0],
        'parent': [1],
        'index': 1,
      });
      await _click(t, 'Back');
      expect(find.text('Copy component'), findsOneWidget);
      expect(calls, hasLength(3));
    },
  );

  testWidgets('No copy of unresolved, compound, peer or opaque event groups', (
    t,
  ) async {
    for (final page in [
      copyPage(event: 'external.success'),
      copyPage(event: 'send.success, other.success'),
      copyPage(notice: 'Audience'),
      copyPage(
        extra: {
          'row_edit': {
            'form': 'send',
            'identity': 'id',
            'revision': 'rev',
            'fields': {'text': 'text'},
          },
        },
      ),
      copyPage(opaque: true),
    ]) {
      await t.pumpWidget(const SizedBox.shrink());
      await _open(t, (data) async => data['op'] == 'actors' ? _project : page);
      expect(find.bySemanticsLabel('Copy to… · 0.0'), findsNothing);
      expect(find.bySemanticsLabel('Duplicate here · 0.0'), findsNothing);
      expect(find.bySemanticsLabel('Duplicate here · 0.0.1'), findsNothing);
    }
  });
  const station = {
    'name': 'station',
    'choices': ['All', 'Bench', 'Lathe'],
    'selected': 1,
  };
  const shift = {
    'name': 'shift',
    'choices': ['Day', 'Night'],
    'selected': 0,
  };
  Data filteredPage({List<Data> choices = const [station, shift]}) => {
    ..._doc,
    'available_filters': {'0.0': choices, '0.1': choices},
    'page': {
      'name': 'home',
      'route': '/',
      'root': {
        'kind': 'column',
        'children': [
          for (final key in ['recent', 'archive'])
            {
              'kind': 'table',
              'target': 'recent_posts',
              'fields': ['title'],
              'properties': {
                'key': {'value': key},
                if (key == 'archive') 'filters': {'value': 'shift'},
              },
              if (key == 'archive')
                'preview_filters': [
                  {
                    'name': 'shift',
                    'choices': ['Day', 'Night'],
                    'default': 'Day',
                  },
                ],
            },
        ],
      },
    },
  };

  testWidgets(
    'Draft columns and row limit affect only one placement on both sizes',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1510, 1400);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      final doc = filteredPage();
      for (final table in doc['page']['root']['children']) {
        table['fields'] = ['created', 'text'];
      }
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return doc;
        return _review;
      });
      await _tap(t, find.text('Table settings').last);
      expect(find.bySemanticsLabel('Back to page'), findsOneWidget);
      expect(find.bySemanticsLabel('Move text up'), findsOneWidget);
      await _tap(t, find.byTooltip('Move text up'));
      await t.enterText(_control('Rows per page'), '101');
      await _click(t, 'Compare page sizes');
      expect(find.text('Choose 1–100 rows per page.'), findsOneWidget);
      expect(find.byType(HugRecordFields), findsNothing);
      await t.enterText(_control('Rows per page'), '1');
      await _click(t, 'Compare page sizes');
      final rows = t.widgetList<HugRecordFields>(find.byType(HugRecordFields));
      expect(rows.where((r) => r.columns.first == 'Created'), hasLength(6));
      expect(rows.where((r) => r.columns.first == 'Text'), hasLength(2));
      await _tap(t, find.byTooltip('Close page preview'));
      expect(calls.map((q) => q['op']), ['actors', 'open']);
      await _click(t, 'Review Python');
      expect(calls.last['operation']['path'], [1]);
      expect(calls.last['operation']['columns'], ['text', 'created']);
      expect(calls.last['operation']['page_size'], 1);
    },
  );

  testWidgets(
    'Keyboard orders filters on one placement, preview stays inert, then review and undo',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1510, 1030);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return filteredPage();
        if (data['mode'] == 'save') return {'target': 4, 'reverse': 'inverse'};
        return _review;
      });
      final button = find.text('Filters').last;
      await t.ensureVisible(button);
      Focus.of(t.element(button)).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('Placement 0.1 · archive'), findsOneWidget);
      expect(find.text('Default · "Bench"'), findsOneWidget);
      final option = find.text('Show station');
      for (int i = 0; i < 18 && !Focus.of(t.element(option)).hasFocus; i++) {
        await t.sendKeyEvent(LogicalKeyboardKey.tab);
        await t.pumpAndSettle();
      }
      expect(Focus.of(t.element(option)).hasFocus, isTrue);
      await t.sendKeyEvent(LogicalKeyboardKey.space);
      await t.pumpAndSettle();
      await _tap(t, find.byTooltip('Move station up'));
      expect(find.text('1 · station'), findsOneWidget);
      await _click(t, 'Compare page sizes');
      expect(
        find.bySemanticsLabel('Station · Archive Bench'),
        findsNWidgets(2),
      );
      expect(find.bySemanticsLabel('Station · Recent Bench'), findsNothing);
      await _tap(t, find.byTooltip('Close page preview'));
      expect(calls.map((q) => q['op']), ['actors', 'open']);
      await _click(t, 'Review Python');
      const operation = {
        'kind': 'set_table_filters',
        'path': [1],
        'filters': ['station', 'shift'],
      };
      expect(calls.last, {
        'op': 'manage',
        'target': 4,
        'revision': 'r1',
        'mode': 'review',
        'operation': operation,
      });
      await _save(t);
      expect(calls.firstWhere((x) => x['mode'] == 'save'), {
        'op': 'manage',
        'target': 4,
        'revision': 'r1',
        'mode': 'save',
        'operation': operation,
        'digest': 'checked',
        'acknowledged': true,
      });
      await _click(t, 'Undo');
      expect(calls.last, {'op': 'reverse', 'token': 'inverse'});
    },
  );

  testWidgets(
    'Narrow table resets only filters and keeps the draft after stale refusal',
    (t) async {
      await t.binding.setSurfaceSize(const Size(340, 660));
      addTearDown(() => t.binding.setSurfaceSize(null));
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return filteredPage();
        throw const FormatException('The reader changed on disk.');
      });
      await _tap(t, find.text('Filters').last);
      await _click(t, 'Reset filters');
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'set_table_filters',
        'path': [1],
        'filters': [],
      });
      expect(find.text('The reader changed on disk.'), findsOneWidget);
      expect(find.text('No filter controls on this table.'), findsOneWidget);
      await _click(t, 'Show station');
      await _click(t, 'Review Python');
      expect(calls.last['operation']['filters'], ['station']);
      expect(calls.where((call) => call['mode'] == 'save'), isEmpty);
    },
  );

  testWidgets(
    'A stale filter is not silently dropped or inferred from a sibling',
    (t) async {
      await _open(
        t,
        (data) async => data['op'] == 'actors'
            ? _project
            : filteredPage(choices: const [station]),
      );
      expect(find.text('Filters'), findsOneWidget);
      await _click(t, 'Filters');
      expect(find.text('Placement 0.0 · recent'), findsOneWidget);
      expect(find.text('Show shift'), findsNothing);
    },
  );
  testWidgets(
    'Narrow saved page reorders columns without losing its connection',
    (t) async {
      await t.binding.setSurfaceSize(const Size(340, 660));
      addTearDown(() => t.binding.setSurfaceSize(null));
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return _doc;
        if (data['mode'] == 'save')
          return {'target': 4, 'reverse': 'server-undo', 'redo': false};
        return _review;
      });
      await _click(t, 'Table settings');
      await _tap(t, find.byTooltip('Move text up'));
      await t.enterText(_control('Rows per page'), '12');
      await t.enterText(_control('Refresh interval in seconds'), '30');
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'set_table_options',
        'path': [2],
        'columns': ['text', 'created'],
        'page_size': 12,
        'refresh_every': 30,
      });
      await _save(t);
      await _click(t, 'Undo');
      expect(calls.last, {'op': 'reverse', 'token': 'server-undo'});
      await _click(t, 'Back');
      expect(find.text('Undo'), findsOneWidget);
    },
  );

  testWidgets(
    'Default site spacing inherits module spacing in draft and review',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1510, 1030);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open')
          return {
            ..._doc,
            'appearance': <Data>[
              {
                'scope': 'app.py',
                'rules': {
                  'shared': {'spacing': 37},
                },
              },
            ],
            'site': {'spacing': 'compact'},
          };
        return _review;
      });
      await _click(t, 'Appearance and navigation');
      for (final (name, px) in [
        ('Default', 37),
        ('Comfortable', 18),
        ('Default', 37),
      ]) {
        await _pick(t, 'Spacing', name);
        await _click(t, 'Compare page sizes');
        await _tap(t, find.byTooltip('Preview 2 style sources'));
        expect(find.text('Spacing · $px px'), findsOneWidget);
        expect(
          find.text('hug.site · shared'),
          px == 18 ? findsOneWidget : findsNothing,
        );
        await _click(t, 'Close');
        await _tap(t, find.byTooltip('Close page preview'));
      }
      expect(calls.length, 2);
      await _click(t, 'Review Python');
      expect(calls.last['operation']['site']['spacing'], isNull);
    },
  );

  testWidgets(
    'Site changes preserve unedited links and disclose protected destinations',
    (t) async {
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open')
          return {
            ..._doc,
            'site_routes': [
              _site,
              {'name': 'desk', 'route': '/desk', 'guarded': true},
            ],
            'site': {
              'navigation': [
                ['Home', '/'],
              ],
              'font': 'system',
              'accent': '#245c90',
            },
          };
        return _review;
      });
      await _click(t, 'Appearance and navigation');
      await _click(t, 'desk · /desk · protected');
      await t.enterText(_control('Label for /desk'), 'Staff');
      await _pick(t, 'Spacing', 'Compact');
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'site',
        'site': {
          'navigation': [
            ['Home', '/'],
            ['Staff', '/desk'],
          ],
          'font': 'system',
          'accent': '#245c90',
          'spacing': 'compact',
        },
      });
    },
  );

  testWidgets(
    'Reviewing a move uses the original gap and leaves Python unchanged on Back',
    (t) async {
      final calls = <Data>[];
      await _open(t, (data) async {
        calls.add(data);
        if (data['op'] == 'actors') return _project;
        if (data['op'] == 'open') return _doc;
        return _review;
      });
      await _tap(t, find.text('Move').last);
      await _pick(t, 'Move to', 'column 0 · Before heading · Community board');
      await _click(t, 'Review Python');
      expect(calls.last['operation'], {
        'kind': 'move_component',
        'path': [2],
        'parent': [],
        'index': 0,
      });
      await _click(t, 'Back');
      expect(calls, hasLength(3));
    },
  );

  testWidgets(
    'HTML preview is explicit and a reviewed CSS save uses its own inverse',
    (t) async {
      const css = 'h1 { color: #225e98; }';
      const style = {
        'css': css,
        'selectors': ['h1'],
        'scope': '.hug.composed main',
        'resources': [],
      };
      final calls = <Data>[];
      var saved = false;
      Future<Data> request(Data payload) async {
        calls.add(payload);
        switch (payload['op']) {
          case 'actors':
            return _project;
          case 'open':
            return {
              ..._doc,
              'site': <String, dynamic>{},
              'website': saved ? style : null,
            };
          case 'website':
          case 'websiteundo':
            if (payload['mode'] == 'preview') {
              return {
                'url': 'http://127.0.0.1:3123/${'a' * 48}',
                'website': style,
              };
            }
            if (payload['acknowledged'] == true) {
              saved = !saved;
              return {'target': 4, 'reverse': 'inverse', 'redo': !saved};
            }
            return {
              'website': saved ? null : style,
              'delete': saved,
              'settings': 'app.hug.toml',
              'site_routes': [
                _site,
                {'name': 'admin', 'route': '/review', 'guarded': true},
              ],
              'review': ['HTML only'],
              'diff': saved ? '-h1' : '+h1',
              'digest': 'receipt',
            };
          default:
            throw StateError('Unexpected action');
        }
      }

      await _open(t, request);
      await _click(t, 'Website CSS');
      await t.enterText(_control('Scoped CSS'), css);
      expect(calls.length, 2);
      await _click(t, 'Preview HTML');
      expect(calls.last, {
        'op': 'website',
        'mode': 'preview',
        'css': css,
        'target': 4,
        'revision': 'r1',
      });
      expect(find.text('Copy preview link'), findsOneWidget);
      await _click(t, 'Done');
      await _click(t, 'Review CSS');
      expect(find.text('Selectors · h1'), findsOneWidget);
      expect(find.text('admin · /review · protected'), findsOneWidget);
      expect(find.text('Resource loads · None'), findsOneWidget);
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Save changes'),
            )
            .onPressed,
        isNull,
      );
      await _click(t, 'Back');
      expect(t.widget<TextField>(_control('Scoped CSS')).controller!.text, css);
      expect(saved, isFalse);
      await _click(t, 'Review CSS');
      const consent = 'I reviewed the CSS, affected pages and resource loads.';
      await _click(t, consent);
      await _click(t, 'Save changes');
      expect(calls.where((c) => c['mode'] == 'save').single, {
        'op': 'website',
        'mode': 'save',
        'target': 4,
        'revision': 'r1',
        'css': css,
        'digest': 'receipt',
        'acknowledged': true,
      });
      await _click(t, 'Undo');
      expect(calls.last, {
        'op': 'websiteundo',
        'target': 4,
        'token': 'inverse',
      });
      expect(
        find.text('Remove the website-only companion file.'),
        findsOneWidget,
      );
      await _click(t, consent);
      await _click(t, 'Save changes');
      expect(saved, isFalse);
      expect(find.text('Redo'), findsOneWidget);
    },
  );

  testWidgets(
    'Reject external preview links and retain the CSS on validation errors',
    (t) async {
      Future<Data> call(Data payload) async {
        switch (payload['op']) {
          case 'actors':
            return _project;
          case 'open':
            return {
              ..._doc,
              'site': <String, dynamic>{},
              'website': {'css': 'p { font-weight: 800; }'},
            };
          case 'website':
            if (payload['mode'] == 'preview')
              return {'url': 'https://example.invalid/'};
            expect(payload['css'], null);
            throw const FormatException('Reopen this page.');
          default:
            throw StateError('Unexpected action');
        }
      }

      await _open(t, call);
      await _click(t, 'Website CSS');
      await _click(t, 'Preview HTML');
      expect(
        find.textContaining('No verified local HTML preview'),
        findsOneWidget,
      );
      expect(find.text('Copy preview link'), findsNothing);
      await _click(t, 'Reset website CSS');
      await _click(t, 'Review CSS');
      expect(find.textContaining('Reopen this page'), findsOneWidget);
      await _click(t, 'Reset website CSS');
      expect(
        t.widget<TextField>(_control('Scoped CSS')).controller!.text,
        'p { font-weight: 800; }',
      );
    },
  );

  testWidgets('Row editing requires explicit choices and supports disconnect', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(348, 665);
    addTearDown(t.view.resetDevicePixelRatio);
    addTearDown(t.view.resetPhysicalSize);
    const mapping = {
      'form': 'change',
      'identity': 'entry',
      'revision': 'revision',
      'fields': {'status': 'status', 'new_note': 'note'},
    };
    const inputs = [
      {'name': 'entry', 'can_identify': true},
      {'name': 'revision', 'can_identify': true},
      {'name': 'status', 'can_identify': false},
      {'name': 'new_note', 'can_identify': true},
    ];
    Data? saved;
    final calls = <Data>[];
    Data doc(Data? edit) => {
      ..._doc,
      'page': {
        'name': 'home',
        'route': '/',
        'root': {
          'kind': 'column',
          'children': [
            {
              'kind': 'table',
              'target': 'recent',
              'fields': ['entry', 'revision', 'task', 'status', 'note'],
              'properties': {
                'refresh_on': {'value': 'begin.success, change.success'},
              },
              if (edit != null) 'row_edit': edit,
            },
            {
              'kind': 'form',
              'target': 'start',
              'binding': 'begin',
              'fields': ['task', 'note'],
            },
            {
              'kind': 'form',
              'target': 'revise',
              'binding': 'change',
              'fields': [for (final i in inputs) i['name']],
              'row_inputs': inputs,
            },
          ],
        },
      },
    };
    Future<Data> call(Data payload) async {
      calls.add(payload);
      switch (payload['op']) {
        case 'actors':
          return _project;
        case 'open':
          return doc(saved);
        case 'manage':
          final operation = payload['operation'];
          if (payload['mode'] == 'review')
            return {..._review, 'page': doc(operation['edit'])['page']};
          saved = operation['edit'];
          return {'target': 4, 'reverse': 'token'};
        default:
          throw StateError('Unexpected edit');
      }
    }

    await _open(t, call);
    await _click(t, 'Row editing');
    await _click(t, 'Review Python');
    expect(find.textContaining('Choose a named correction'), findsOneWidget);
    await _click(t, 'Correction form');
    expect(find.text('begin · start'), findsNothing);
    await _tap(t, find.text('change · revise').last);
    await _click(t, 'Identity input');
    expect(find.text('status'), findsNothing);
    await _tap(t, find.text('entry').last);
    await _pick(t, 'Revision input', 'revision');
    await _pick(t, 'Column for status', 'status');
    await _click(t, 'Review Python');
    expect(
      find.textContaining('Select a different displayed column'),
      findsOneWidget,
    );
    expect(calls.where((x) => x['op'] == 'manage'), isEmpty);
    await _pick(t, 'Column for new_note', 'note');
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_row_edit',
      'path': [0],
      'edit': mapping,
    });
    await _click(t, 'Back');
    expect(saved, isNull);
    await _click(t, 'Review Python');
    await _save(t);
    expect(saved, mapping);
    expect(find.text('On success · Read recent · 0.0 again'), findsNWidgets(2));
    expect(find.text('Edit refresh of recent · 0.0'), findsNWidgets(2));
    expect(find.text('Edit mapping from recent · 0.0'), findsOneWidget);
    expect(find.text('Prefill new_note from note'), findsOneWidget);
    expect(
      find.text('Refresh after begin.success, change.success'),
      findsOneWidget,
    );
    await _click(t, 'Row editing');
    await _click(t, 'Disconnect row editing');
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_row_edit',
      'path': [0],
      'edit': null,
    });
    await _save(t);
    expect(saved, isNull);
  });
  testWidgets('Only a second public page can be selected after success', (
    t,
  ) async {
    String? saved;
    final calls = <Data>[];
    Data doc(String? destination) => {
      ..._doc,
      'site_routes': [
        _site,
        {'name': 'thanks', 'route': '/thanks', 'guarded': false},
        {'name': 'internal', 'route': '/internal', 'guarded': true},
      ],
      'success_inputs': {
        '0.0': ['email', 'text'],
      },
      'page': {
        'name': 'home',
        'route': '/',
        'root': {
          'kind': 'column',
          'children': [
            {
              'kind': 'form',
              'target': 'create_post',
              'fields': ['email', 'text'],
              'properties': {
                'clear_on_success': {'value': 'text'},
                if (destination != null)
                  'navigate_on_success': {'value': destination},
              },
            },
          ],
        },
      },
    };
    Future<Data> call(Data payload) async {
      calls.add(payload);
      switch (payload['op']) {
        case 'actors':
          return _project;
        case 'open':
          return doc(saved);
        case 'manage':
          final next = payload['operation']['destination'];
          if (payload['mode'] == 'review')
            return {..._review, 'page': doc(next)['page']};
          saved = next;
          return {'target': 4, 'reverse': 'token'};
        default:
          throw StateError('Unexpected edit');
      }
    }

    await _open(t, call);
    await _click(t, 'Success destination');
    await _click(t, 'Destination after success');
    expect(find.text('internal · /internal'), findsNothing);
    expect(find.text('home · /'), findsNothing);
    await _tap(t, find.text('thanks · /thanks').last);
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_success_destination',
      'path': [0],
      'destination': '/thanks',
    });
    await _click(t, 'Back');
    expect(saved, isNull);
    await _click(t, 'Review Python');
    await _save(t);
    expect(saved, '/thanks');
    // The catalog available to this editor omitted the destination.
    expect(find.bySemanticsLabel('Duplicate here · 0.0'), findsNothing);
    expect(find.text('On success · Open /thanks in Flutter'), findsOneWidget);
    expect(find.text('Clear · text'), findsOneWidget);
    await _click(t, 'After success');
    expect(find.textContaining('This form opens /thanks'), findsOneWidget);
    expect(find.text('Focus after success'), findsNothing);
    await _tap(t, find.byTooltip('Back to page'));
    await _click(t, 'Success destination');
    await _pick(t, 'Destination after success', 'Stay on this page');
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_success_destination',
      'path': [0],
      'destination': null,
    });
    await _save(t);
    expect(saved, isNull);
  });

  testWidgets('Focus and navigation cannot be configured together', (t) async {
    await _open(
      t,
      (payload) async => switch (payload['op']) {
        'actors' => _project,
        'open' => {
          ..._doc,
          'site_routes': [
            _site,
            {'name': 'thanks', 'route': '/thanks', 'guarded': false},
          ],
        },
        _ => throw StateError('Unexpected edit'),
      },
    );
    expect(find.text('Success destination'), findsNothing);
    await _click(t, 'After success');
    expect(find.text('Focus after success'), findsOneWidget);
    expect(find.textContaining('save with focus unchanged'), findsOneWidget);
  });
  testWidgets('Insert, review and change a guarded link and an inert PNG', (
    t,
  ) async {
    final calls = <Data>[];
    final layers = <Data>[
      {
        'kind': 'heading',
        'properties': {
          'text': {'value': 'Library'},
        },
      },
    ];
    Data doc(List<Data> children) => {
      ..._doc,
      'asset_prefixes': ['/assets', '/gallery/media'],
      'site_routes': [
        _site,
        {'name': 'staff', 'route': '/team', 'guarded': true},
      ],
      'page': {
        'name': 'home',
        'route': '/',
        'root': {'kind': 'column', 'children': children},
      },
    };
    Future<Data> call(Data payload) async {
      calls.add(payload);
      switch (payload['op']) {
        case 'actors':
          return _project;
        case 'open':
          return doc(layers);
        case 'manage':
          final op = payload['operation'];
          final next = [...layers];
          final item = op['component'] ?? op;
          final isLink = item['label'] != null;
          final node = {
            'kind': isLink ? 'link' : 'image',
            'properties': {
              'path': {
                'value':
                    item['destination'] ?? item['image_path'] ?? item['path'],
              },
              if (isLink)
                'label': {'value': item['label']}
              else
                'alt': {'value': item['alt']},
            },
          };
          if (op['kind'] == 'insert') {
            next.insert(op['index'], node);
          } else {
            next[op['path'].single] = node;
          }
          if (payload['mode'] == 'review')
            return {..._review, 'page': doc(next)['page']};
          layers
            ..clear()
            ..addAll(next);
          return {'target': 4, 'reverse': 'token'};
        default:
          throw StateError('Unexpected operation');
      }
    }

    await _open(t, call);
    await _click(t, 'Insert in column 0');
    await _pick(t, 'Component', 'Page link');
    await t.enterText(_control('Link label'), 'Staff area');
    await _click(t, 'Review Python');
    expect(find.textContaining('Choose a page in this module'), findsOneWidget);
    expect(calls.where((e) => e['op'] == 'manage'), isEmpty);
    await _pick(t, 'Link destination', 'staff · /team · Guarded');
    expect(find.textContaining('link grants no access'), findsOneWidget);
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'insert',
      'parent': [],
      'index': 1,
      'component': {'kind': 'link', 'label': 'Staff area', 'path': '/team'},
    });
    await _click(t, 'Back');
    expect(layers, hasLength(1));
    await _click(t, 'Review Python');
    await _save(t);
    expect(find.text('Staff area · /team'), findsOneWidget);
    await _click(t, 'Edit link');
    await _pick(t, 'Link destination', 'home · /');
    expect(find.textContaining('has no access provider'), findsOneWidget);
    await t.enterText(_control('Link label'), 'Return');
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_link',
      'path': [1],
      'label': 'Return',
      'destination': '/',
    });
    await _save(t);
    expect(find.text('Return · /'), findsOneWidget);

    await _click(t, 'Insert in column 0');
    await _pick(t, 'Component', 'Local PNG');
    expect(
      find.textContaining('do not protect the asset mount'),
      findsOneWidget,
    );
    await _click(t, 'Review Python');
    expect(
      find.textContaining('Choose a declared asset mount'),
      findsOneWidget,
    );
    await _pick(t, 'Asset mount', '/assets');
    final count = calls.length;
    for (final bad in [
      '../desk.png',
      '/elsewhere/logo.png',
      'https://example.invalid/desk.png',
      'desk.jpg',
      'x%2fdesk.png',
    ]) {
      await t.enterText(_control('PNG path'), bad);
      await _click(t, 'Review Python');
      expect(find.textContaining('Enter a relative PNG'), findsOneWidget);
    }
    await t.enterText(_control('PNG path'), 'photos/desk.png');
    await _click(t, 'Review Python');
    expect(find.textContaining('Enter a text alternative'), findsOneWidget);
    expect(calls, hasLength(count));
    await t.enterText(_control('Text alternative'), 'Return slot');
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'insert',
      'parent': [],
      'index': 2,
      'component': {
        'kind': 'image',
        'alt': 'Return slot',
        'path': '/assets/photos/desk.png',
      },
    });
    await _save(t);
    expect(find.text('Image · Return slot'), findsOneWidget);
    expect(
      find.text('/assets/photos/desk.png · Not loaded in preview'),
      findsOneWidget,
    );
    await _click(t, 'Edit image');
    expect(
      t.widget<TextField>(_control('PNG path')).controller!.text,
      'photos/desk.png',
    );
    await _pick(t, 'Asset mount', '/gallery/media');
    await t.enterText(_control('PNG path'), 'line.png');
    await _click(t, 'Decorative image');
    expect(_control('Text alternative'), findsNothing);
    await _click(t, 'Review Python');
    expect(calls.last['operation'], {
      'kind': 'set_image',
      'path': [2],
      'image_path': '/gallery/media/line.png',
      'alt': '',
    });
    await _save(t);
    expect(find.text('Decorative image'), findsOneWidget);
  });
  testWidgets('No inferred asset mounts or link destinations', (t) async {
    await _open(
      t,
      (payload) async => switch (payload['op']) {
        'actors' => _project,
        'open' => {..._doc, 'site_routes': null},
        _ => throw StateError('Unexpected operation'),
      },
    );
    await _click(t, 'Insert in column 0');
    await _click(t, 'Component');
    expect(find.text('Heading'), findsWidgets);
    expect(find.text('Page link'), findsNothing);
    expect(find.text('Local PNG'), findsNothing);
  });
  testWidgets(
    'Only explicit destructive forms warn, including unsupported previews',
    (t) async {
      Data form(String name, String? flag, {bool unsupported = false}) => {
        'kind': 'form',
        'target': name,
        'fields': [if (unsupported) 'file'],
        'properties': {
          'button': {'value': 'Run $name'},
          if (flag != null) 'destructive': {'value': flag},
        },
      };
      final doc = {
        ..._doc,
        'site_routes': [
          _site,
          {'name': 'thanks', 'route': '/thanks', 'guarded': false},
        ],
        'page': {
          'name': 'home',
          'route': '/',
          'root': {
            'kind': 'column',
            'children': [
              form('erase', 'true'),
              form('preview', 'false'),
              form('remove', null),
              form('purge', 'true', unsupported: true),
            ],
          },
        },
      };
      await _open(
        t,
        (payload) async => switch (payload['op']) {
          'actors' => _project,
          'open' => doc,
          _ => throw StateError('Unexpected operation'),
        },
      );
      expect(find.text('Destructive action'), findsOneWidget);
      expect(find.textContaining('Destructive action · purge'), findsOneWidget);
      expect(find.text('Success destination'), findsNWidgets(2));
      final controls = t.widgetList<HugForm>(find.byType(HugForm));
      expect(
        controls
            .where((w) => w.form['destructive'] == true)
            .single
            .form['title'],
        'Erase',
      );
      expect(controls.every((w) => w.inert), isTrue);
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Run erase'),
            )
            .onPressed,
        isNull,
      );
    },
  );
}
