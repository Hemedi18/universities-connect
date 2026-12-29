import 'dart:async';
import 'dart:math' as math;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'api.dart';
part 'catalog.dart';
part 'details.dart';
part 'account.dart';
part 'trade.dart';

const jade = Color(0xff007658),
    ink = Color(0xff122b25),
    muted = Color(0xff5d716a),
    paper = Color(0xfff4f7f6),
    tint = Color(0xffdef5ea),
    line = Color(0xffdbe6e1);
const strong = TextStyle(
  fontWeight: FontWeight.w700,
  color: ink,
  letterSpacing: -.3,
);
const note = TextStyle(fontSize: 12, height: 1.24, color: muted);
const gap = SizedBox(height: 12);
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(UConnect(market: Market(Api())..start()));
}

class UConnect extends StatelessWidget {
  const UConnect({super.key, required this.market});
  final Market market;
  @override
  Widget build(BuildContext context) => Scope(
    market: market,
    child: MaterialApp(
      title: 'U-Connect',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: paper,
        colorScheme: ColorScheme.fromSeed(
          seedColor: jade,
          primary: jade,
          surface: Colors.white,
          onSurface: ink,
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: Colors.white,
          surfaceTintColor: Colors.transparent,
          foregroundColor: ink,
          centerTitle: false,
          elevation: 0,
          toolbarHeight: 52,
          titleTextStyle: TextStyle(
            fontWeight: FontWeight.w700,
            fontSize: 19,
            color: ink,
            letterSpacing: -.5,
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 13,
          ),
          filled: true,
          fillColor: Colors.white,
          hintStyle: const TextStyle(color: muted, fontSize: 14),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(13),
            borderSide: const BorderSide(color: line),
          ),
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(13)),
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            minimumSize: const Size(44, 46),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(13),
            ),
            padding: const EdgeInsets.symmetric(horizontal: 15),
            textStyle: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ),
      home: const Start(),
    ),
  );
}

class Scope extends InheritedNotifier<Market> {
  const Scope({super.key, required Market market, required super.child})
    : super(notifier: market);
}

extension MarketContext on BuildContext {
  Market get market => dependOnInheritedWidgetOfExactType<Scope>()!.notifier!;
  Market get store => getInheritedWidgetOfExactType<Scope>()!.notifier!;
  Future<T?> push<T>(Widget child) =>
      Navigator.of(this).push<T>(MaterialPageRoute(builder: (_) => child));
  void info(Object text) {
    if (!mounted) return;
    ScaffoldMessenger.of(this)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(text.toString()),
          duration: const Duration(seconds: 3),
          behavior: SnackBarBehavior.floating,
        ),
      );
  }

  Future<void> launch(String url) async {
    try {
      if (await Device.open(url)) return;
    } catch (_) {}
    if (mounted) info('Hakuna programu ya kufungua kiungo hiki.');
  }

  Future<bool> signedIn() async =>
      store.user != null || (await push<bool>(const SignIn()) ?? false);
}

String money(num amount) =>
    'TSh ${amount.round().toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',')}';
String person(Data? user) => user?['name'] ?? 'Akaunti';
String shortTime(String iso) {
  final time = DateTime.parse(iso).toUtc().add(const Duration(hours: 3));
  return '${time.day}/${time.month}  ${time.hour.toString().padLeft(2, "0")}:${time.minute.toString().padLeft(2, "0")}';
}

Widget block(Widget child, {double padding = 14}) => Container(
  padding: EdgeInsets.all(padding),
  decoration: BoxDecoration(
    color: Colors.white,
    borderRadius: BorderRadius.circular(16),
  ),
  child: child,
);

class Start extends StatelessWidget {
  const Start({super.key});
  @override
  Widget build(BuildContext context) {
    final market = context.market;
    if (market.ready) return const Home();
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Brand(),
              const SizedBox(height: 22),
              if (market.failure != null)
                Empty(
                  market.failure!,
                  icon: Icons.wifi_off_rounded,
                  retry: market.start,
                )
              else
                const SizedBox(
                  width: 140,
                  child: LinearProgressIndicator(minHeight: 2),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class Brand extends StatelessWidget {
  const Brand({super.key});
  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 30,
        height: 30,
        decoration: BoxDecoration(
          color: jade,
          borderRadius: BorderRadius.circular(10),
        ),
        child: const Icon(
          Icons.local_mall_rounded,
          color: Colors.white,
          size: 19,
        ),
      ),
      const SizedBox(width: 7),
      Flexible(
        child: FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            'U-Connect',
            style: strong.copyWith(
              fontSize: 21,
              letterSpacing: -1.1,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ),
    ],
  );
}

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int tab = 0;
  final used = {0};
  Future<void> select(int index) async {
    if (index == 2 || index == 4) {
      if (!await context.signedIn() || !mounted) return;
    }
    if (index == 2) {
      await context.push(const SellerPage());
      return;
    }
    setState(() {
      used.add(index);
      tab = index;
    });
  }

  @override
  Widget build(BuildContext context) {
    final market = context.market;
    const pages = [
      Feed(),
      Feed(mode: 'shops'),
      SizedBox.shrink(),
      Feed(mode: 'saved'),
      Inbox(),
    ];
    const labels = ['Bidhaa', 'Maduka', 'Uza', 'Hifadhi', 'Ujumbe'];
    const icons = [
      Icons.grid_view_rounded,
      Icons.storefront_outlined,
      Icons.add_rounded,
      Icons.favorite_outline_rounded,
      Icons.chat_bubble_outline_rounded,
    ];
    final current = tab == 4 && market.user == null ? 0 : tab;
    return PopScope(
      canPop: current == 0,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) select(0);
      },
      child: Scaffold(
        appBar: AppBar(
          titleSpacing: 13,
          title: current == 0
              ? const Brand()
              : Text(current == 3 ? 'Nilizohifadhi' : labels[current]),
          actions: [
            IconButton(
              tooltip: 'Oda zangu',
              onPressed: () async {
                if (await context.signedIn() && context.mounted) {
                  context.push(const Orders());
                }
              },
              icon: const Icon(Icons.receipt_long_outlined, size: 22),
            ),
            IconButton(
              tooltip: 'Akaunti',
              onPressed: () => context.push(const Account()),
              icon: CircleAvatar(
                radius: 16,
                backgroundColor: tint,
                foregroundColor: jade,
                child: market.user == null
                    ? const Icon(Icons.person_outline_rounded, size: 21)
                    : Text(
                        person(market.user).characters.first.toUpperCase(),
                        style: strong,
                      ),
              ),
            ),
            const SizedBox(width: 4),
          ],
        ),
        body: IndexedStack(
          index: current,
          children: [
            for (var i = 0; i < pages.length; i++)
              used.contains(i) && (i != 4 || current == 4)
                  ? KeyedSubtree(
                      key: ValueKey('$i-${market.user?["id"]}'),
                      child: pages[i],
                    )
                  : const SizedBox.shrink(),
          ],
        ),
        bottomNavigationBar: Container(
          decoration: const BoxDecoration(
            color: Colors.white,
            border: Border(top: BorderSide(color: line)),
          ),
          child: SafeArea(
            top: false,
            child: Row(
              children: [
                for (var i = 0; i < 5; i++)
                  Expanded(
                    child: InkWell(
                      onTap: () => select(i),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 6),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            AnimatedContainer(
                              duration: const Duration(milliseconds: 180),
                              width: 44,
                              height: 29,
                              decoration: BoxDecoration(
                                color: i == 2
                                    ? jade
                                    : current == i
                                    ? tint
                                    : Colors.transparent,
                                borderRadius: BorderRadius.circular(11),
                              ),
                              child: Icon(
                                icons[i],
                                color: i == 2
                                    ? Colors.white
                                    : current == i
                                    ? jade
                                    : muted,
                                size: 22,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              labels[i],
                              style: TextStyle(
                                fontSize: 11,
                                fontWeight: current == i
                                    ? FontWeight.w800
                                    : FontWeight.w500,
                                color: current == i ? jade : muted,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class Empty extends StatelessWidget {
  const Empty(
    this.title, {
    super.key,
    this.retry,
    this.icon = Icons.inventory_2_outlined,
  });
  final String title;
  final VoidCallback? retry;
  final IconData icon;
  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, color: jade, size: 34),
          gap,
          Text(
            title,
            textAlign: TextAlign.center,
            style: const TextStyle(color: muted, fontSize: 15),
          ),
          if (retry != null)
            TextButton(onPressed: retry, child: const Text('Jaribu tena')),
        ],
      ),
    ),
  );
}

class Photo extends StatelessWidget {
  const Photo(
    this.url, {
    super.key,
    this.width,
    this.height,
    this.fit = BoxFit.cover,
    this.pixels = 440,
  });
  final String? url;
  final double? width, height;
  final BoxFit fit;
  final int pixels;
  @override
  Widget build(BuildContext context) {
    const placeholder = Center(
      child: Icon(Icons.image_outlined, color: Color(0xff92a9a0)),
    );
    return Container(
      width: width,
      height: height,
      color: const Color(0xffe8efec),
      child: url == null
          ? placeholder
          : Image.network(
              url!,
              fit: fit,
              cacheWidth: pixels,
              filterQuality: FilterQuality.low,
              frameBuilder: (_, child, frame, sync) =>
                  frame == null ? placeholder : child,
              errorBuilder: (_, a, b) => placeholder,
            ),
    );
  }
}
