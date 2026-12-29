import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  void sitePriority(bool pageLayer, String? font) {
    testWidgets(
      'authored site wins over keyed form overrides, page layer $pageLayer, font $font',
      (t) async {
        t.view.devicePixelRatio = 1;
        t.view.physicalSize = const Size(900, 900);
        addTearDown(t.view.reset);
        final messages = <String>[];
        await t.pumpWidget(
          Application(
            request: (message) async {
              messages.add(message['action']);
              return {
                'navigation': {
                  'route': '/',
                  'view': 'first',
                  'back': false,
                  'menu': [],
                  'theme': {'accent': '#245c90', 'font': font},
                },
                'root': {
                  'kind': 'column',
                  if (pageLayer)
                    'appearance': [
                      {
                        'rules': {
                          'shared': {
                            'scale': 150,
                            'density': 'compact',
                            'accent': '#203040',
                            'font': 'mono',
                          },
                        },
                      },
                    ],
                  'children': [
                    {'kind': 'heading', 'text': 'Workspace', 'level': 1},
                    {
                      'kind': 'form',
                      'id': 'save',
                      'title': 'New',
                      'button': 'Record',
                      'fields': [
                        {'name': 'note', 'kind': 'str'},
                      ],
                      'style': {
                        'shared': {'radius': 3},
                        'narrow': {'accent': '#aa3300', 'font': 'serif'},
                      },
                    },
                  ],
                },
              };
            },
          ),
        );
        await t.pumpAndSettle();
        await t.enterText(find.byType(TextField), 'Clay');
        for (final width in [900.0, 390.0, 900.0]) {
          t.view.physicalSize = Size(width, 900);
          await t.pumpAndSettle();
          final heading = Theme.of(t.element(find.text('Workspace')));
          final form = Theme.of(t.element(find.byType(TextField)));
          final base = Theme.of(t.element(find.byType(Scaffold).first));
          expect(form.colorScheme, heading.colorScheme);
          expect(
            form.colorScheme,
            hugTheme(
              base.brightness,
              accent: const Color(0xff245c90),
            ).colorScheme,
          );
          final system = base.textTheme.bodyMedium!.fontFamily;
          final inherited = pageLayer ? 'monospace' : system;
          expect(form.textTheme.bodyMedium!.fontFamily, switch (font) {
            'mono' => 'monospace',
            'system' => system,
            _ => width < 600 ? 'serif' : inherited,
          });
          expect(
            form.visualDensity,
            pageLayer ? VisualDensity.compact : base.visualDensity,
          );
          expect(
            form.textTheme.bodyMedium!.fontSize,
            base.textTheme.bodyMedium!.fontSize! * (pageLayer ? 1.5 : 1),
          );
          expect(
            (form.inputDecorationTheme.border as OutlineInputBorder)
                .borderRadius,
            BorderRadius.circular(3),
          );
          expect(
            t.widget<TextField>(find.byType(TextField)).controller!.text,
            'Clay',
          );
        }
        expect(messages, ['open']);
      },
    );
  }

  for (final pageLayer in [false, true]) {
    for (final font in ['mono', 'system', null]) {
      sitePriority(pageLayer, font);
    }
  }

  testWidgets(
    'nested preview keeps the site accent and applies serif only to headings',
    (t) async {
      const site = {'accent': '#245c90', 'font': 'serif-headings'};
      await t.pumpWidget(
        MaterialApp(
          theme: hugTheme(Brightness.dark),
          home: HugAppearance(
            layers: const [],
            child: Builder(
              builder: (context) => Theme(
                data: hugSiteTheme(context, site),
                child: const HugAppearance(
                  layers: [
                    {
                      'rules': {
                        'shared': {'radius': 3},
                      },
                    },
                  ],
                  child: HugAppearance(
                    layers: [
                      {
                        'rules': {
                          'shared': {'accent': '#aa3300', 'font': 'mono'},
                        },
                      },
                    ],
                    child: Text('Body'),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      final theme = Theme.of(t.element(find.text('Body')));
      expect(theme.textTheme.headlineMedium!.fontFamily, 'serif');
      expect(theme.textTheme.headlineSmall!.fontFamily, 'serif');
      expect(theme.textTheme.bodyMedium!.fontFamily, 'monospace');
      expect(
        theme.colorScheme,
        hugTheme(Brightness.dark, accent: const Color(0xff245c90)).colorScheme,
      );
    },
  );

  for (final (spacing, expected) in [
    (null, 37.0),
    ('compact', 10.0),
    ('comfortable', 18.0),
    ('spacious', 28.0),
  ]) {
    testWidgets('site accent preserves scale and spacing $spacing', (t) async {
      await t.pumpWidget(
        Application(
          request: (_) async => {
            'navigation': {
              'route': '/',
              'view': 'first',
              'back': false,
              'menu': [],
              'theme': {'accent': '#245c90', 'spacing': spacing},
            },
            'root': {
              'kind': 'column',
              'appearance': [
                {
                  'rules': {
                    'shared': {
                      'scale': 150,
                      'spacing': 37,
                      'accent': '#203040',
                      'density': 'compact',
                    },
                  },
                },
              ],
              'children': [
                {'kind': 'heading', 'text': 'Workspace', 'level': 1},
                {'kind': 'text', 'text': 'Details'},
              ],
            },
          },
        ),
      );
      await t.pumpAndSettle();
      final heading = find.text('Workspace');
      final theme = Theme.of(t.element(heading));
      final base = hugTheme(theme.brightness, accent: const Color(0xff245c90));
      expect(theme.colorScheme, base.colorScheme);
      expect(
        t.widget<Text>(heading).style!.fontSize,
        Theme.of(t.element(find.byType(Scaffold).first))
                .textTheme
                .headlineMedium!
                .fontSize! *
            1.5,
      );
      expect(theme.visualDensity, VisualDensity.compact);
      expect(
        t.getTopLeft(find.text('Details')).dy - t.getBottomLeft(heading).dy,
        closeTo(expected, 0.01),
      );
    });
  }

  testWidgets(
    'site previews inherit contrast and keep body and heading roles',
    (tester) async {
      const style = {'accent': '#245c90', 'font': 'serif-headings'};
      expect(hugSiteSpacing({}), 18);
      expect(hugSiteSpacing({'spacing': 'compact'}), 10);
      expect(hugSiteSpacing({'spacing': 'spacious'}), 28);
      for (final contrast in [false, true]) {
        await tester.pumpWidget(
          MaterialApp(
            home: MediaQuery(
              data: MediaQueryData(highContrast: contrast),
              child: Builder(
                builder: (context) {
                  final current = Theme.of(context);
                  final expected = contrast
                      ? current
                      : hugTheme(
                          current.brightness,
                          accent: const Color(0xff245c90),
                        );
                  final preview = hugSiteTheme(context, style);
                  expect(preview.colorScheme, expected.colorScheme);
                  expect(preview.textTheme.headlineMedium?.fontFamily, 'serif');
                  expect(
                    preview.textTheme.bodyMedium,
                    ThemeData.localize(
                      expected,
                      expected.typography.geometryThemeFor(
                        MaterialLocalizations.of(context).scriptCategory,
                      ),
                    ).textTheme.bodyMedium,
                  );
                  return const SizedBox.shrink();
                },
              ),
            ),
          ),
        );
      }
    },
  );

  testWidgets('only a confirmed write opens the linked list and reads once', (
    tester,
  ) async {
    final messages = <String>[];
    var saves = 0;
    var visits = 0;
    Future<Data> request(Data m) async {
      messages.add(m['action']);
      if (m['action'] == 'submit') {
        saves++;
        if (saves == 1) return {'error': 'Invalid amount.'};
        return {'result': 'Saved', 'next_page': '/history'};
      }
      if (m['action'] == 'read') {
        return {
          'rows': [
            ['Entry'],
          ],
        };
      }
      if (m['action'] == 'navigate' && ++visits == 1) {
        return {'error': 'Cannot open history.'};
      }
      final home = m['action'] != 'navigate';
      return {
        'navigation': {
          'route': home ? '/' : '/history',
          'view': 'v${messages.length}',
          'back': !home,
          'menu': [],
          'theme': {},
        },
        'root': home
            ? {
                'kind': 'form',
                'title': 'New',
                'id': 'save',
                'button': 'Record',
                'fields': [],
              }
            : {
                'kind': 'table',
                'id': 'list',
                'title': 'History',
                'columns': ['Name'],
              },
      };
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    for (final expected in [
      'Invalid amount.',
      'Cannot open history.',
      'Entry',
    ]) {
      await tester.tap(find.text('Record'));
      await tester.pumpAndSettle();
      expect(find.text(expected), findsOneWidget);
    }
    expect(messages, [
      'open',
      'submit',
      'submit',
      'navigate',
      'submit',
      'navigate',
      'read',
    ]);
  });
  testWidgets(
    "inline link, keyboard Back and site menu retain a draft and isolate writes",
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(360, 740);
      addTearDown(tester.view.reset);
      final write = Completer<Data>();
      final messages = <Data>[];
      int version = 0;

      Future<Data> request(Data msg) async {
        messages.add(msg);
        if (msg['action'] == 'submit') return write.future;
        final home = msg['path'] != '/next';
        return {
          'navigation': {
            'route': home ? '/' : '/next',
            'back': !home,
            'view': 'v${++version}',
            'menu': [
              {'text': 'Home', 'path': '/'},
              {'text': 'Next', 'path': '/next'},
              {'text': 'Private'},
            ],
            'theme': {
              'accent': '#245c90',
              'spacing': 'compact',
              'font': 'serif-headings',
            },
          },
          'root': {
            'kind': 'column',
            'children': [
              {'kind': 'heading', 'text': home ? 'First page' : 'Second page'},
              {
                'kind': 'form',
                'id': 'save',
                'title': 'Note',
                'button': 'Save',
                'fields': [
                  {'name': 'note', 'kind': 'str'},
                ],
              },
              if (home) {'kind': 'link', 'text': 'Details', 'path': '/next'},
            ],
          },
        };
      }

      Future<void> press(Finder target) async {
        await tester.ensureVisible(target);
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      await tester.pumpWidget(Application(request: request));
      await tester.pumpAndSettle();
      expect(find.text('First page'), findsOneWidget);
      expect(find.text('Private (unavailable)'), findsOneWidget);
      void expectCurrent(String name) {
        final label = find.text(name);
        final context = tester.element(label);
        final scheme = Theme.of(context).colorScheme;
        expect(
          DefaultTextStyle.of(context).style.color,
          scheme.onSecondaryContainer,
        );
        final button = tester.widget<TextButton>(
          find.widgetWithText(TextButton, name),
        );
        expect(button.onPressed, isNull);
        expect(
          button.style?.backgroundColor?.resolve({WidgetState.disabled}),
          scheme.secondaryContainer,
        );
        final unavailable = tester.element(find.text('Private (unavailable)'));
        expect(
          DefaultTextStyle.of(unavailable).style.color,
          isNot(scheme.onSecondaryContainer),
        );
      }

      expectCurrent('Home');
      await tester.enterText(find.byType(TextField), 'draft');
      await press(find.text('Details'));
      expectCurrent('Next');
      expect(find.text('Second page'), findsOneWidget);
      expect(find.text('draft'), findsNothing);
      await tester.enterText(find.byType(TextField), 'different');
      Focus.of(tester.element(find.byIcon(Icons.arrow_back))).requestFocus();
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(find.text('draft'), findsOneWidget);
      await tester.tap(find.text('Save'));
      await tester.pump();
      await tester.tap(find.text('Next'));
      await tester.pump();
      expect(find.textContaining('Wait for the result'), findsOneWidget);
      expect(messages.last['action'], 'submit');
      expect(messages.last['view'], 'v3');
      write.complete({'result': 'done'});
      await tester.pumpAndSettle();
      await press(find.text('Next'));
      expect(find.text('different'), findsOneWidget);
      expect(messages.map((m) => m['action']), [
        'open',
        'navigate',
        'back',
        'submit',
        'navigate',
      ]);
    },
  );

  testWidgets('hidden page pauses polling and refreshes on return', (
    tester,
  ) async {
    final views = <String>[];
    int version = 0;
    Future<Data> request(Data message) async {
      if (message['action'] == 'read') {
        views.add(message['view']);
        return {
          'rows': [
            ['Row ${views.length}'],
          ],
        };
      }
      final first = message['action'] != 'navigate';
      return {
        'navigation': {
          'route': first ? '/' : '/details',
          'view': 'v${++version}',
          'menu': [
            {'text': 'Details', 'path': '/details'},
          ],
          'back': !first,
          'theme': {},
        },
        'root': first
            ? {
                'kind': 'table',
                'id': 'recent',
                'title': 'Recent',
                'columns': ['Name'],
                'every': 10,
              }
            : {'kind': 'text', 'text': 'Elsewhere'},
      };
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    expect(find.text('Row 1'), findsOneWidget);
    await tester.tap(find.text('Details'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 25));
    expect(views, ['v1']);
    await tester.tap(find.bySemanticsLabel('Back'));
    await tester.pumpAndSettle();
    expect(views, ['v1', 'v3']);
    expect(find.text('Row 2'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
