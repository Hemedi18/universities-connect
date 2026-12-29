part of 'main.dart';

class ProductPage extends StatefulWidget {
  const ProductPage(this.id, {super.key});
  final int id;
  @override
  State<ProductPage> createState() => _ProductPageState();
}

class _ProductPageState extends State<ProductPage> {
  Data? item;
  String? error;
  int index = 0;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final data = await context.store.request('item/${widget.id}/');
      if (mounted) {
        setState(() {
          item = data;
          index = 0;
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = item;
    final own = context.market.user?['id'] == p?['seller'];
    final photos = (p?['photos'] as List? ?? []).cast<String>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Bidhaa'),
        actions: [
          if (p != null)
            IconButton(
              tooltip: 'Nakili kiungo',
              icon: const Icon(Icons.link_rounded),
              onPressed: () {
                Clipboard.setData(ClipboardData(text: p['url']));
                context.info('Kiungo kimenakiliwa.');
              },
            ),
          Heart(widget.id),
        ],
      ),
      body: error != null
          ? Empty(error!, retry: load)
          : p == null
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: load,
              child: ListView(
                padding: const EdgeInsets.only(bottom: 18),
                children: [
                  SizedBox(
                    height: math.min(
                      330,
                      MediaQuery.sizeOf(context).height * .35,
                    ),
                    child: Stack(
                      fit: StackFit.expand,
                      children: [
                        if (photos.isEmpty)
                          Photo(p['image'])
                        else
                          PageView.builder(
                            itemCount: photos.length,
                            onPageChanged: (i) => setState(() => index = i),
                            itemBuilder: (_, i) => InteractiveViewer(
                              maxScale: 4,
                              child: Photo(
                                photos[i],
                                fit: BoxFit.contain,
                                pixels: 1080,
                              ),
                            ),
                          ),
                        if (photos.length > 1)
                          Positioned(
                            bottom: 10,
                            right: 12,
                            child: Chip(
                              label: Text('${index + 1}/${photos.length}'),
                              visualDensity: VisualDensity.compact,
                            ),
                          ),
                      ],
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(p['title'], style: strong.copyWith(fontSize: 20)),
                        const SizedBox(height: 4),
                        Wrap(
                          spacing: 14,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              money(p['price']),
                              style: strong.copyWith(
                                color: jade,
                                fontSize: 23,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            if (p['before'] != null)
                              Text(
                                money(p['before']),
                                style: note.copyWith(
                                  decoration: TextDecoration.lineThrough,
                                ),
                              ),
                          ],
                        ),
                        Text(
                          "${stateLabel(p)}  ·  Zipo ${p['stock']}  ·  Kiwango cha chini ${p['minimum']}",
                          style: const TextStyle(color: muted, fontSize: 13),
                        ),
                        gap,
                        block(
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              InkWell(
                                onTap: () => context.push(
                                  ShopPage(p['seller'], p['shop']),
                                ),
                                child: Row(
                                  children: [
                                    const CircleAvatar(
                                      radius: 20,
                                      backgroundColor: tint,
                                      child: Icon(
                                        Icons.storefront_outlined,
                                        color: jade,
                                      ),
                                    ),
                                    const SizedBox(width: 10),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Text(p['shop'], style: strong),
                                          Text(p['area'], style: note),
                                        ],
                                      ),
                                    ),
                                    if (p['verified'])
                                      const Icon(
                                        Icons.verified,
                                        size: 17,
                                        color: jade,
                                      ),
                                    const Icon(Icons.chevron_right),
                                  ],
                                ),
                              ),
                              if (p['meeting'] != '' || p['area'] != '')
                                Padding(
                                  padding: const EdgeInsets.only(top: 10),
                                  child: InkWell(
                                    onTap: () => context.launch(p['map']),
                                    child: Row(
                                      children: [
                                        const Icon(
                                          Icons.place_outlined,
                                          color: jade,
                                          size: 18,
                                        ),
                                        Expanded(
                                          child: Text(
                                            [
                                              p['meeting'],
                                              p['area'],
                                            ].where((e) => e != '').join(', '),
                                            style: const TextStyle(color: jade),
                                          ),
                                        ),
                                        const Icon(
                                          Icons.open_in_new,
                                          size: 16,
                                          color: jade,
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        ),
                        gap,
                        if (p['description'] != '')
                          Text(
                            p['description'],
                            style: const TextStyle(height: 1.45),
                          ),
                        for (final spec in rows(p['specs']))
                          Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Text("${spec['name']} · ${spec['value']}"),
                          ),
                        if (!own && p['available']) ...[
                          gap,
                          OutlinedButton.icon(
                            icon: const Icon(Icons.local_shipping_outlined),
                            label: const Text('Agiza · Lipa ukipokea'),
                            onPressed: () async {
                              if (await context.signedIn() && context.mounted) {
                                if (context.store.user?['id'] == p['seller']) {
                                  return;
                                }
                                if (await context.push<bool>(Checkout(p)) ==
                                    true) {
                                  load();
                                }
                              }
                            },
                          ),
                        ],
                        gap,
                        const Text(
                          'Kutaneni eneo lenye watu. Kagua bidhaa kabla ya kulipa taslimu.',
                          style: note,
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
      bottomNavigationBar: p == null
          ? null
          : bottom(
              own
                  ? Row(
                      children: [
                        Expanded(
                          child: OutlinedButton(
                            onPressed: () async {
                              await context.push(Editor(id: p['id']));
                              load();
                            },
                            child: const Text('Hariri'),
                          ),
                        ),
                        if (p['available']) ...[
                          const SizedBox(width: 10),
                          Expanded(
                            child: FilledButton(
                              onPressed: () async {
                                await recordSale(context, p);
                                load();
                              },
                              child: const Text('Imeuzwa'),
                            ),
                          ),
                        ],
                      ],
                    )
                  : p['available']
                  ? Contacts(p['seller'], p['shop'], p['phone'], product: p)
                  : const Text(
                      'Bidhaa haipatikani kwa sasa.',
                      textAlign: TextAlign.center,
                    ),
            ),
    );
  }
}

Widget bottom(Widget child) => Material(
  color: Colors.white,
  child: SafeArea(
    top: false,
    child: Padding(
      padding: const EdgeInsets.fromLTRB(12, 9, 12, 10),
      child: child,
    ),
  ),
);

class Contacts extends StatelessWidget {
  const Contacts(this.id, this.name, this.phone, {this.product, super.key});
  final int id;
  final String name, phone;
  final Data? product;
  @override
  Widget build(BuildContext context) {
    final p = product;
    final body = p == null
        ? 'Habari! Naomba maelezo kuhusu duka lako.'
        : "Habari! ${p['title']} ya ${money(p['price'])} bado ipo? Tunaweza kukutana wapi?";
    return Row(
      children: [
        Expanded(
          child: FilledButton.icon(
            onPressed: () async {
              if (await context.signedIn() &&
                  context.mounted &&
                  context.store.user?['id'] != id) {
                context.push(
                  Thread(id, name, product: p, draft: p == null ? '' : body),
                );
              }
            },
            icon: const Icon(Icons.chat_bubble_outline_rounded, size: 16),
            label: const FittedBox(child: Text('Ujumbe')),
          ),
        ),
        if (phone != '') ...[
          const SizedBox(width: 7),
          Expanded(
            child: FilledButton.tonal(
              style: FilledButton.styleFrom(
                backgroundColor: tint,
                foregroundColor: jade,
                padding: const EdgeInsets.symmetric(horizontal: 6),
              ),
              onPressed: () => context.launch(
                Uri.https('wa.me', '/$phone', {
                  'text': p == null ? body : "$body\n${p['url']}",
                }).toString(),
              ),
              child: const FittedBox(child: Text('WhatsApp')),
            ),
          ),
          const SizedBox(width: 5),
          IconButton.filledTonal(
            tooltip: 'Piga simu',
            style: IconButton.styleFrom(
              backgroundColor: paper,
              foregroundColor: ink,
            ),
            icon: const Icon(Icons.call_outlined),
            onPressed: () => context.launch('tel:+$phone'),
          ),
        ],
      ],
    );
  }
}

Future<void> recordSale(
  BuildContext context,
  Data p, {
  bool deal = false,
}) async {
  int qty = p['minimum'];
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (_, update) => AlertDialog(
        title: Text(p['title']),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              deal
                  ? 'Thibitisha baada ya kupokea pesa.'
                  : 'Kwa mauzo ya simu au WhatsApp pekee. Oda na mauzo ya mazungumzo thibitisha huko.',
            ),
            gap,
            Quantity(
              qty,
              p['minimum'],
              p['stock'],
              (v) => update(() => qty = v),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Acha'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Nimepokea pesa'),
          ),
        ],
      ),
    ),
  );
  if (confirmed != true || !context.mounted) return;
  try {
    final market = context.store;
    await market.request(
      "${deal ? 'chat/deal/${p['id']}/sold' : 'business/manage/${p['id']}/sale'}/",
      form: {'previous': p['stock'], 'quantity': qty},
    );
    market.refresh();
    if (context.mounted) context.info('Mauzo yamehifadhiwa.');
  } catch (e) {
    if (context.mounted) context.info(e);
  }
}

class Quantity extends StatelessWidget {
  const Quantity(this.qty, this.min, this.max, this.change, {super.key});
  final int qty, min, max;
  final ValueChanged<int> change;
  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      IconButton(
        onPressed: qty > min ? () => change(qty - 1) : null,
        icon: const Icon(Icons.remove_circle_outline),
      ),
      Text('$qty', style: strong),
      IconButton(
        onPressed: qty < max ? () => change(qty + 1) : null,
        icon: const Icon(Icons.add_circle_outline),
      ),
    ],
  );
}
