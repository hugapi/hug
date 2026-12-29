import 'dart:ui' show Tristate;

import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/visual_block.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_application_test.dart' show writer, records;

const _writer = {
  'kind': 'tool',
  'visual_block': true,
  'id': 'compose',
  'control': writer,
  'label': 'Entry',
};
const _reader = {
  'kind': 'tool',
  'visual_block': true,
  'id': 'history',
  'control': records,
  'label': 'Review',
};

class _Session {
  int reads = 0, writes = 0;
  Future<void> open(WidgetTester t, Data block) async {
    addTearDown(t.view.reset);
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1024, 960);
    await t.pumpWidget(
      Application(
        request: (message) async {
          switch (message['action']) {
            case 'open':
              return {'root': block};
            case 'read':
              expect(message['id'], 'activities');
              reads++;
              return {
                'rows': [
                  [writes == 0 ? 'Drawing' : 'Painting', '9:55', 'Morgan'],
                ],
              };
            case 'submit':
              expect(message['id'], 'create_activity');
              expect(message['values']['activity.name'], 'Painting');
              writes++;
              return {'result': 'Saved'};
            default:
              throw StateError('Unexpected request');
          }
        },
      ),
    );
    await t.pumpAndSettle();
  }
}

Future<void> _tap(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

void main() {
  testWidgets('Changing child order preserves the active draft and snapshot', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, const {
      'kind': 'column',
      'visual_block': true,
      'variants': {
        'narrow': {
          'order': ['history'],
        },
      },
      'children': [_writer, _reader],
    });
    final editor = t.state<EditableTextState>(find.byType(EditableText));
    for (final (index, width) in [390.0, 1040.0, 390.0].indexed) {
      t.view.physicalSize = Size(width, 960);
      await t.pumpAndSettle();
      final field = find.byType(TextField);
      final reader = find.text('Activities');
      expect(t.getTopLeft(reader).dy < t.getTopLeft(field).dy, width == 390);
      if (index == 0) {
        await t.enterText(field, 'Painting');
        await t.pumpAndSettle();
      }
      expect(t.state(find.byType(EditableText)), same(editor));
      expect(editor.widget.focusNode.hasFocus, isTrue);
      expect(find.text('Painting'), findsOneWidget);
      expect(find.text('Drawing'), findsOneWidget);
      expect((session.reads, session.writes), (1, 0));
    }
  });

  testWidgets('Linked order keeps source gaps and follows visual Tab order', (
    t,
  ) async {
    final gaps = <int>[];
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: HugVisualBlock(
            node: const {
              'kind': 'column',
              'variants': {
                'wide': {
                  'order': ['hidden', 'last'],
                },
              },
              'children': [
                {'kind': 'tool', 'id': 'copy/first'},
                {
                  'kind': 'text',
                  'id': 'copy/hidden',
                  'text': 'Hidden',
                  'variants': {
                    'wide': {'visible': false},
                  },
                },
                {'kind': 'tool', 'id': 'copy/middle'},
                {'kind': 'tool', 'id': 'copy/last'},
              ],
            },
            gap: (_, index, _) {
              gaps.add(index);
              return const SizedBox.shrink();
            },
            render: (item) => TextButton(
              onPressed: () => fail('Traversal must not invoke an action'),
              child: Text(item['id']),
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    expect(find.text('Hidden'), findsNothing);
    expect(gaps, [3, 0, 2, 4]);
    for (final name in ['copy/last', 'copy/first', 'copy/middle']) {
      await t.sendKeyEvent(LogicalKeyboardKey.tab);
      await t.pumpAndSettle();
      expect(
        Focus.of(t.element(find.text(name))).hasFocus,
        isTrue,
        reason: name,
      );
    }
  });

  testWidgets('An unwrapped row can stack without replacing focused tools', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, const {
      'kind': 'row',
      'visual_block': true,
      'wrap': false,
      'variants': {
        'narrow': {'layout': 'column'},
      },
      'children': [_writer, _reader],
    });
    final field = find.byType(TextField);
    final reader = find.text('Activities');
    final editor = t.state<EditableTextState>(find.byType(EditableText));
    for (final (index, width) in [390.0, 1040.0, 390.0].indexed) {
      t.view.physicalSize = Size(width, 960);
      await t.pumpAndSettle();
      if (width == 390) {
        expect(t.getTopLeft(reader).dy, greaterThan(t.getBottomLeft(field).dy));
        expect(t.getTopLeft(reader).dx, lessThan(t.getTopRight(field).dx));
      } else {
        expect(t.getTopLeft(reader).dx, greaterThan(t.getTopRight(field).dx));
      }
      if (index == 0) {
        await t.enterText(field, 'Painting');
        await t.pumpAndSettle();
      }
      expect(t.state(find.byType(EditableText)), same(editor));
      expect(editor.widget.focusNode.hasFocus, isTrue);
      expect(find.text('Painting'), findsOneWidget);
      expect((session.reads, session.writes), (1, 0));
    }
  });

  testWidgets('A wide grid ignores row wrapping and keeps the heading first', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, const {
      'kind': 'row',
      'visual_block': true,
      'wrap': false,
      'variants': {
        'wide': {'layout': 'grid'},
      },
      'children': [
        {'kind': 'heading', 'text': 'Journal'},
        _writer,
        _reader,
      ],
    });
    final heading = find.text('Journal');
    final form = find.text('Create activity');
    final reader = find.text('Activities');
    expect(t.getBottomLeft(heading).dy, lessThan(t.getTopLeft(form).dy));
    expect(t.getTopLeft(form).dx, lessThan(t.getTopLeft(reader).dx));
    expect((session.reads, session.writes), (1, 0));
  });

  testWidgets('Run from a linked column identifies just the chosen placement', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, {
      'kind': 'column',
      'children': [
        for (final name in ['Main', 'Annex'])
          {
            'kind': 'column',
            'id': name,
            'label': name,
            'visual_block': true,
            'initial_path': name == 'Annex',
            'initial_target': name == 'Annex',
            'children': [
              {'kind': 'heading', 'text': 'Shelves', 'id': '$name/start'},
            ],
          },
        _reader,
      ],
    });
    final target = find.bySemanticsLabel('Annex');
    expect(target, findsOneWidget);
    expect(
      t.getSemantics(target).getSemanticsData().flagsCollection.isFocused,
      Tristate.isTrue,
    );
    expect(find.text('Shelves'), findsNWidgets(2));
    expect(
      t.getRect(target).contains(t.getCenter(find.text('Shelves').first)),
      isFalse,
    );
    expect(
      t.getRect(target).contains(t.getCenter(find.text('Shelves').last)),
      isTrue,
    );
    expect(session.reads, 1);
    expect(session.writes, 0);
  });

  testWidgets(
    'nested contextual heading owns focus independently of its card',
    (t) async {
      final session = _Session();
      await session.open(t, {
        'kind': 'column',
        'children': [
          {
            'kind': 'card',
            'visual_block': true,
            'label': 'Workshop',
            'initial_path': true,
            'children': [
              {
                'kind': 'heading',
                'text': 'Directions',
                'level': 2,
                'initial_target': true,
                'initial_path': true,
              },
            ],
          },
          _reader,
        ],
      });
      final title = t.getSemantics(find.text('Directions')).getSemanticsData();
      expect(title.headingLevel, 2);
      expect(title.flagsCollection.isFocused, Tristate.isTrue);
      expect(
        t
            .getSemantics(find.text('Workshop'))
            .getSemanticsData()
            .flagsCollection
            .isFocused,
        isNot(Tristate.isTrue),
      );
      expect(session.reads, 1);
      expect(session.writes, 0);
    },
  );

  for (final manual in [false, true]) {
    testWidgets(
      'hidden launch target reports without dispatch (manual $manual)',
      (t) async {
        final session = _Session();
        await session.open(t, {
          'kind': 'column',
          'initial_path': true,
          'children': [
            {
              if (manual) ...{
                ..._writer,
                'manual_visibility': true,
                'control': {
                  ...writer,
                  'id': 'unlinked',
                  'initial_action': true,
                },
              } else ...{
                'kind': 'heading',
                'text': 'Wide heading',
                'initial_target': true,
              },
              'initial_path': true,
              'variants': {
                'wide': {'visible': false},
              },
            },
            _reader,
          ],
        });
        final notice = find.text(
          'The requested item is hidden in this layout.',
        );
        final target = find.text(manual ? 'Save' : 'Wide heading');
        expect(notice, findsOneWidget);
        expect(target, findsNothing);
        t.view.physicalSize = const Size(390, 960);
        await t.pumpAndSettle();
        expect(notice, findsNothing);
        expect(target, findsOneWidget);
        t.view.physicalSize = const Size(1024, 960);
        await t.pumpAndSettle();
        expect(notice, findsOneWidget);
        expect(session.reads, 1);
        expect(session.writes, 0);
      },
    );
  }

  testWidgets('authored and adaptive headings expose their visual hierarchy', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, {
      'kind': 'column',
      'children': [
        for (int level = 1; level <= 6; level++)
          {'kind': 'heading', 'text': 'Level $level', 'level': level},
        {'kind': 'heading', 'text': 'Adaptive', 'visual_block': true},
      ],
    });
    final inherited = find.text('Adaptive');
    final theme = Theme.of(t.element(inherited)).textTheme;
    expect(t.widget<Text>(inherited).style, theme.headlineMedium);
    expect(t.getSemantics(inherited).getSemanticsData().headingLevel, 1);
    var previous = double.infinity;
    for (int level = 1; level <= 6; level++) {
      final heading = find.text('Level $level');
      expect(t.getSemantics(heading).getSemanticsData().headingLevel, level);
      final size = t.widget<Text>(heading).style!.fontSize!;
      expect(size, lessThan(previous));
      previous = size;
    }
    expect(session.reads, 0);
    expect(session.writes, 0);
  });

  testWidgets('Crowded rows wrap labels in reading order and stack on phones', (
    t,
  ) async {
    t.platformDispatcher.textScaleFactorTestValue = 1.6;
    addTearDown(t.platformDispatcher.clearTextScaleFactorTestValue);
    final session = _Session();
    await session.open(t, {
      'kind': 'row',
      'visual_block': true,
      'gap': 128,
      'children': [
        for (var i = 0; i < 8; i++)
          {'kind': 'label', 'text': 'Stop $i', 'padding': i.isEven ? 8 : 0},
      ],
    });
    for (final width in [840.0, 390.0, 840.0]) {
      t.view.physicalSize = Size(width, 1080);
      await t.pumpAndSettle();
      Rect? previous;
      var adjacent = false;
      for (var i = 0; i < 8; i++) {
        final label = t.getRect(find.text('Stop $i'));
        expect(label.width, greaterThan(0));
        expect(label.right, lessThanOrEqualTo(width));
        if (previous != null) {
          if (label.top >= previous.bottom) {
            expect(label.top - previous.bottom, greaterThanOrEqualTo(128));
          } else {
            adjacent = true;
            expect(label.left - previous.right, greaterThanOrEqualTo(128));
          }
        }
        previous = label;
      }
      expect(adjacent, width == 840);
      expect(t.takeException(), isNull);
    }
    expect(session.reads + session.writes, 0);
  });

  testWidgets(
    'Unwrapped rows scroll past large gaps without losing text or drafts',
    (t) async {
      final session = _Session();
      await session.open(t, const {
        'kind': 'row',
        'visual_block': true,
        'wrap': false,
        'gap': 128,
        'children': [
          {'kind': 'label', 'text': 'Start', 'flex': 2},
          {'kind': 'spacer', 'min_width': 32, 'max_width': 32},
          {'kind': 'text', 'text': 'End', 'padding': 8},
          _writer,
          _reader,
        ],
      });
      final start = find.text('Start'), end = find.text('End');
      // The wider view still allocates the original 2/6 share after four gaps.
      final wide = (1024 - 32 - 4 * 128) * 2 / 6;
      expect(t.getSize(start).width, wide);
      await t.enterText(find.byType(TextField), 'Painting');
      t.view.physicalSize = const Size(390, 844);
      await t.pumpAndSettle();
      FocusManager.instance.primaryFocus?.unfocus();
      await t.pumpAndSettle();
      await t.ensureVisible(start);
      await t.pumpAndSettle();
      expect(t.getSize(start).width, greaterThan(0));
      expect(t.getSize(end).width, greaterThan(0));
      expect(t.getRect(end).left - t.getRect(start).right, 2 * 128 + 32 + 8);
      final before = t.getRect(end).left;
      await t.drag(start, const Offset(-150, 0));
      await t.pumpAndSettle();
      expect(t.getRect(end).left, lessThan(before));
      t.view.physicalSize = const Size(1024, 960);
      await t.pumpAndSettle();
      expect(t.getSize(start).width, wide);
      expect(find.text('Painting'), findsOneWidget);
      expect(session.reads, 1);
      expect(session.writes, 0);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets('Field target changes leave the draft intact without running', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, const {
      'kind': 'column',
      'children': [
        {
          ..._writer,
          'inputs': {
            'activity.name': {
              'narrow': {'label': 'Task', 'hint': 'Brief title', 'rows': 3},
            },
          },
        },
      ],
    });
    TextField input() => t.widget<TextField>(find.byType(TextField));
    expect(input().decoration!.labelText, contains('Activity name'));
    await t.enterText(find.byType(TextField), 'Bench');
    t.view.physicalSize = const Size(390, 830);
    await t.pumpAndSettle();
    expect(input().decoration!.labelText, contains('Task'));
    expect(input().maxLines, 3);
    expect(input().controller!.text, 'Bench');
    t.view.physicalSize = const Size(1040, 860);
    await t.pumpAndSettle();
    expect(input().maxLines, 1);
    expect(input().controller!.text, 'Bench');
    expect(session.writes, 0);
    expect(session.reads, 0);
  });
  testWidgets(
    'Resolve nested content by simulated renderer and width without rebinding',
    (t) async {
      Future<void> show(String renderer, double width) => t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MediaQuery(
              data: MediaQueryData(size: Size(width, 600)),
              child: HugAppearance(
                layers: const [],
                renderer: renderer,
                child: HugVisualBlock(
                  node: const {
                    'kind': 'column',
                    'id': 'main',
                    'children': [
                      {
                        'kind': 'heading',
                        'id': 'intro',
                        'text': 'Default',
                        'variants': {
                          'web': {'text': 'Browser'},
                          'web+narrow': {
                            'text': 'Short',
                            'kind': 'tool',
                            'target': 'untrusted',
                          },
                        },
                      },
                    ],
                  },
                  render: (_) => throw StateError('Never bind on resize'),
                ),
              ),
            ),
          ),
        ),
      );
      await show('web', 480);
      expect(find.text('Short'), findsOneWidget);
      await show('web', 840);
      expect(find.text('Browser'), findsOneWidget);
      await show('native', 480);
      expect(find.text('Default'), findsOneWidget);
    },
  );
  testWidgets(
    'Nested dimensions replace one axis at a time and resolve before alignment',
    (t) async {
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      Future<void> check(
        String renderer,
        double width,
        Size inside,
        double left,
        double height,
      ) async {
        t.view.physicalSize = Size(width, 800);
        await t.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: HugAppearance(
                  renderer: renderer,
                  layers: const [],
                  child: HugVisualBlock(
                    node: const {
                      'kind': 'column',
                      'max_width': 510,
                      'variants': {
                        'narrow': {'width': 340},
                      },
                      'children': [
                        {
                          'kind': 'column',
                          'id': 'panel',
                          'padding': 8,
                          'min_width': 290,
                          'max_width': 300,
                          'min_height': 120,
                          'max_height': 120,
                          'variants': {
                            'native+narrow': {
                              'width': 'auto',
                              'height': 'auto',
                            },
                            'web': {
                              'width': {'max': 200},
                              'height': {'max': 52},
                              'padding': 12,
                              'align': 'center',
                            },
                            'web+narrow': {
                              'width': 196,
                              'height': {'min': 142},
                              'align': 'end',
                            },
                          },
                          'children': [
                            {
                              'kind': 'label',
                              'text': 'Inside',
                              'id': 'label',
                              'min_height': 64,
                            },
                          ],
                        },
                      ],
                    },
                    render: (_) => throw StateError('Display only'),
                  ),
                ),
              ),
            ),
          ),
        );
        await t.pumpAndSettle();
        // The outer slot fills its parent. Measure the inner slot to include
        // the resolved padding and to detect a stale minimum causing scroll.
        final child = find.byKey(const ValueKey<dynamic>('label'));
        expect(t.getSize(child), inside);
        expect(t.getTopLeft(child).dx, left);
        expect(
          t.getSize(find.byKey(const ValueKey<dynamic>('panel'))).height,
          height,
        );
        expect(t.takeException(), isNull);
      }

      await check('native', 1024, const Size(284, 64), 8, 120);
      await check('web', 1024, const Size(176, 64), 167, 52);
      await check('web', 390, const Size(172, 64), 156, 142);
      await check('native', 390, const Size(324, 64), 8, 80);
      await check('native', 1024, const Size(284, 64), 8, 120);
    },
  );

  testWidgets(
    'Changing ancestor and tool bounds keeps the focused draft and reader mounted',
    (t) async {
      final session = _Session();
      await session.open(t, const {
        'kind': 'column',
        'visual_block': true,
        'variants': {
          'wide': {
            'width': 720,
            'height': {'max': 740},
          },
        },
        'children': [
          {
            ..._writer,
            'max_width': 480,
            'variants': {
              'narrow': {'width': 'auto', 'height': 320},
            },
          },
          {
            ..._reader,
            'variants': {
              'narrow': {
                'height': {'max': 180},
                'width': {'min': 300},
              },
            },
          },
        ],
      });
      t.view.physicalSize = const Size(390, 900);
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'Painting');
      await t.pumpAndSettle();
      final focus = FocusManager.instance.primaryFocus;
      expect(focus, isNotNull);
      final narrow = t.getSize(find.byType(TextField)).width;
      for (final width in [1024.0, 390.0]) {
        t.view.physicalSize = Size(width, 900);
        await t.pumpAndSettle();
        expect(FocusManager.instance.primaryFocus, same(focus));
        expect(find.text('Painting'), findsOneWidget);
        expect(
          t.getSize(find.byType(TextField)).width,
          width == 390 ? equals(narrow) : greaterThan(narrow),
        );
        expect(
          t.getSize(find.byKey(const ValueKey<dynamic>('compose'))).width,
          width == 390 ? 358.0 : 720.0,
        );
        if (width == 390) {
          expect(
            t.getSize(find.byKey(const ValueKey<dynamic>('compose'))).height,
            320,
          );
        }
        expect(session.reads, 1);
        expect(session.writes, 0);
        expect(t.takeException(), isNull);
      }
    },
  );

  testWidgets('launch visits only the reviewed tab in a sidebar, once', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, {
      'kind': 'sidebar',
      'children': [
        records,
        {
          'id': 'workflow',
          'title': 'Workflow',
          'kind': 'tabs',
          'initial_path': true,
          'children': [
            _reader,
            {
              ..._writer,
              'initial_path': true,
              'control': {...writer, 'initial_field': 'activity.name'},
            },
          ],
        },
      ],
    });
    expect(session.reads, 0);
    expect(session.writes, 0);
    expect(find.text('Save'), findsOneWidget);
    expect(
      t.widget<EditableText>(find.byType(EditableText).last).focusNode.hasFocus,
      isTrue,
    );
    await _tap(t, find.text('Review'));
    expect(session.reads, 1);
    expect(find.text('Drawing'), findsOneWidget);
    expect(session.writes, 0);
    await _tap(t, find.text('Entry'));
    expect(find.text('Save'), findsOneWidget);
    expect(session.reads, 1);
  });

  testWidgets(
    'Nested card and weighted row keep draft, refresh identity and responsive view',
    (t) async {
      final session = _Session();
      await session.open(t, const {
        'kind': 'group',
        'visual_block': true,
        'id': 'outer',
        'label': 'Sketchbook',
        'children': [
          {
            'kind': 'card',
            'visual_block': true,
            'padding': 10,
            'label': 'Journal',
            'children': [
              {
                'kind': 'help',
                'text': 'Write about your day.',
                'variants': {
                  'narrow': {'visible': false},
                },
              },
              {'kind': 'divider'},
              {
                'kind': 'row',
                'id': 'writing',
                'visual_block': true,
                'gap': 12,
                'children': [
                  {..._writer, 'flex': 2},
                  {..._reader, 'flex': 3},
                ],
              },
            ],
          },
        ],
      });
      expect(find.text('Sketchbook'), findsOneWidget);
      expect(find.text('Journal'), findsOneWidget);
      expect(find.text('Write about your day.'), findsOneWidget);
      final x =
          t.getTopLeft(find.text('Activities')).dx -
          t.getTopLeft(find.text('Create activity')).dx;
      expect(x, closeTo((1024 - 32 - 20 - 12) * .4 + 12, .1));
      expect(find.byType(Table), findsOneWidget);
      await t.enterText(find.byType(TextField), 'Painting');
      t.view.physicalSize = const Size(390, 830);
      await t.pumpAndSettle();
      expect(find.text('Write about your day.'), findsNothing);
      expect(find.byType(Table), findsNothing);
      expect(find.text('Painting'), findsOneWidget);
      expect(session.reads, 1);
      expect(session.writes, 0);
      await _tap(t, find.text('Save'));
      expect(session.writes, 1);
      expect(session.reads, 2);
      expect(find.text('Drawing'), findsNothing);
      expect(find.text('Painting'), findsNWidgets(2));
    },
  );

  testWidgets(
    'Unvisited tabs stay idle, hidden reads pause and drafts survive navigation',
    (t) async {
      final session = _Session();
      await session.open(t, const {
        'kind': 'tabs',
        'visual_block': true,
        'children': [_writer, _reader],
      });
      expect(session.reads, 0);
      await t.enterText(find.byType(TextField), 'Painting');
      await _tap(t, find.widgetWithText(ChoiceChip, 'Review'));
      expect(session.reads, 1);
      expect(find.text('9:55'), findsOneWidget);
      await _tap(t, find.widgetWithText(ChoiceChip, 'Entry'));
      expect(find.text('Painting'), findsOneWidget);
      await _tap(t, find.text('Save'));
      expect(session.writes, 1);
      expect(session.reads, 1);
      await _tap(t, find.widgetWithText(ChoiceChip, 'Review'));
      expect(session.reads, 2);
      expect(session.writes, 1);
      expect(find.text('Painting'), findsOneWidget);
    },
  );

  testWidgets('Unverified wrappers and unknown leaves never invoke a control', (
    t,
  ) async {
    final session = _Session();
    await session.open(t, const {
      'kind': 'column',
      'children': [
        {'kind': 'tool', 'control': records, 'visual_block': false},
        {
          'kind': 'tool',
          'visual_block': true,
          'control': {'kind': 'unknown'},
        },
      ],
    });
    expect(find.text('Unsupported component.'), findsNWidgets(2));
    expect(session.reads + session.writes, 0);
  });

  testWidgets(
    'A constrained row scrolls and a decorative stack preserves layer alignment',
    (t) async {
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: HugVisualBlock(
                node: const {
                  'kind': 'column',
                  'children': [
                    {
                      'kind': 'row',
                      'visual_block': true,
                      'wrap': false,
                      'gap': 0,
                      'children': [
                        {'kind': 'label', 'text': 'Start', 'min_width': 600},
                        {'kind': 'label', 'text': 'End', 'min_width': 480},
                      ],
                    },
                    {
                      'kind': 'stack',
                      'align': 'center',
                      'children': [
                        {
                          'kind': 'text',
                          'text': 'Background',
                          'min_height': 100,
                        },
                        {'kind': 'icon', 'icon': 'star', 'label': 'Mark'},
                      ],
                    },
                  ],
                },
                render: (_) => throw StateError('No controls'),
              ),
            ),
          ),
        ),
      );
      expect(t.getTopLeft(find.text('End')).dx, 600);
      await t.drag(find.text('Start'), const Offset(-300, 0));
      await t.pumpAndSettle();
      expect(t.getTopLeft(find.text('End')).dx, lessThan(600));
      expect(
        t.getCenter(find.byIcon(Icons.star)),
        t.getCenter(find.text('Background')),
      );
    },
  );

  testWidgets(
    'Very narrow control slots scroll instead of clipping actions or rebuilding readers',
    (t) async {
      final session = _Session();
      await session.open(t, const {
        'kind': 'row',
        'visual_block': true,
        'wrap': false,
        'children': [
          {..._writer, 'flex': 24},
          {..._reader, 'flex': 1, 'max_width': 180, 'max_height': 200},
        ],
      });
      t.view.physicalSize = const Size(320, 680);
      await t.pumpAndSettle();
      expect(session.reads, 1);
      expect(session.writes, 0);
      expect(t.takeException(), isNull);
      await _tap(t, find.text('Refresh'));
      expect(session.reads, 2);
    },
  );
}
