part of 'main.dart';

class Inbox extends StatefulWidget {
  const Inbox({super.key});
  @override
  State<Inbox> createState() => _InboxState();
}

class _InboxState extends State<Inbox> {
  List<Data>? chats;
  String? error;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final data = await context.store.request('chat/inbox/');
      if (mounted) {
        setState(() {
          chats = rows(data['results']);
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    }
  }

  @override
  Widget build(BuildContext context) => RefreshIndicator(
    onRefresh: load,
    child: ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(10),
      children: [
        if (error != null)
          Empty(error!, retry: load)
        else if (chats == null)
          const Center(child: CircularProgressIndicator())
        else if (chats!.isEmpty)
          const Empty(
            'Fungua bidhaa na uguse Ujumbe ili kuanza mazungumzo.',
            icon: Icons.chat_bubble_outline_rounded,
          )
        else
          for (final data in chats!)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: ListTile(
                tileColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                ),
                leading: CircleAvatar(
                  backgroundColor: tint,
                  child: Text(
                    (data['name'] as String).characters.first.toUpperCase(),
                  ),
                ),
                title: Text(
                  data['name'],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: strong,
                ),
                subtitle: Text(
                  data['message'],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(shortTime(data['time']), style: note),
                    if (data['unread'] > 0)
                      Badge(
                        backgroundColor: jade,
                        label: Text(data['unread'].toString()),
                      ),
                  ],
                ),
                onTap: () async {
                  await context.push(Thread(data['id'], data['name']));
                  if (mounted) load();
                },
              ),
            ),
      ],
    ),
  );
}

class Thread extends StatefulWidget {
  const Thread(this.id, this.name, {super.key, this.product, this.draft = ''});
  final int id;
  final String name, draft;
  final Data? product;
  @override
  State<Thread> createState() => _ThreadState();
}

class _ThreadState extends State<Thread> {
  late final input = TextEditingController(text: widget.draft);
  late Data? product = widget.product;
  final messages = <int, Data>{};
  final scroll = ScrollController();
  late final Timer poll;
  List<Data> pending = [];
  String? error;
  bool busy = false, sending = false, more = false, started = false;
  int lastRead = 0;
  String get path => 'chat/${widget.id}/';
  @override
  void initState() {
    super.initState();
    load();
    poll = Timer.periodic(const Duration(seconds: 7), (_) {
      if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed &&
          ModalRoute.isCurrentOf(context) == true) {
        load();
      }
    });
  }

  @override
  void dispose() {
    poll.cancel();
    input.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<void> load({bool older = false}) async {
    if (busy) return;
    busy = true;
    final initial = !started;
    final query = initial
        ? ''
        : older
        ? '?before=${messages.keys.reduce(math.min)}'
        : '?after=$lastRead';
    try {
      final data = await context.store.request('$path$query');
      if (!mounted) return;
      setState(() {
        for (final entry in rows(data['results'])) {
          messages[entry['id']] = entry;
          if (!older) lastRead = entry['id'];
        }
        pending = rows(data['pending']);
        if (initial || older) more = data['more'];
        started = true;
        error = null;
      });
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    } finally {
      busy = false;
    }
  }

  Future<void> send() async {
    final body = input.text.trim();
    if (body.isEmpty || sending) return;
    setState(() => sending = true);
    try {
      final data = await context.store.request(
        path,
        form: {'body': body, if (product != null) 'item': product!['id']},
      );
      if (!mounted) return;
      setState(() {
        messages[data['id']] = data;
        product = null;
        input.clear();
      });
      if (scroll.hasClients) scroll.jumpTo(0);
    } catch (e) {
      if (mounted) context.info(e);
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ids = messages.keys.toList()..sort((a, b) => b.compareTo(a));
    return Scaffold(
      appBar: AppBar(title: Text(widget.name)),
      body: SafeArea(
        child: Column(
          children: [
            if (pending.isNotEmpty)
              SizedBox(
                height: 54,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  children: [
                    for (final deal in pending)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 6),
                        child: ActionChip(
                          avatar: const Icon(Icons.payments_outlined),
                          label: Text("Imeuzwa?  ${deal['title']}"),
                          onPressed: () async {
                            await recordSale(context, deal, deal: true);
                            if (mounted) load();
                          },
                        ),
                      ),
                  ],
                ),
              ),
            if (error != null)
              TextButton(onPressed: load, child: Text('$error Jaribu tena')),
            Expanded(
              child: !started && error == null
                  ? const Center(child: CircularProgressIndicator())
                  : ListView.builder(
                      controller: scroll,
                      padding: const EdgeInsets.all(12),
                      reverse: true,
                      itemCount: ids.length + (more ? 1 : 0),
                      itemBuilder: (_, i) {
                        if (i == ids.length) {
                          return TextButton(
                            onPressed: () => load(older: true),
                            child: const Text('Ujumbe wa awali'),
                          );
                        }
                        final m = messages[ids[i]]!;
                        final bool mine = m['mine'];
                        return Align(
                          alignment: mine
                              ? Alignment.centerRight
                              : Alignment.centerLeft,
                          child: Container(
                            constraints: BoxConstraints(
                              maxWidth: MediaQuery.sizeOf(context).width * .81,
                            ),
                            margin: const EdgeInsets.only(bottom: 7),
                            padding: const EdgeInsets.fromLTRB(11, 7, 11, 5),
                            decoration: BoxDecoration(
                              color: mine ? tint : Colors.white,
                              borderRadius: BorderRadius.circular(14),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                if (m['item'] != null)
                                  InkWell(
                                    onTap: () =>
                                        context.push(ProductPage(m['item'])),
                                    child: Text(
                                      '↗ ${m['title']}',
                                      style: strong.copyWith(color: jade),
                                    ),
                                  ),
                                if (m['image'] != null)
                                  Photo(
                                    m['image'],
                                    height: 160,
                                    fit: BoxFit.contain,
                                  ),
                                if (m['body'] != '') Text(m['body']),
                                Text(
                                  shortTime(m['time']),
                                  style: note.copyWith(fontSize: 10),
                                ),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
            ),
            if (product != null)
              ListTile(
                dense: true,
                title: Text(
                  product!['title'],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: strong,
                ),
                trailing: IconButton(
                  tooltip: 'Ondoa bidhaa',
                  icon: const Icon(Icons.close),
                  onPressed: () => setState(() => product = null),
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(9, 2, 8, 8),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: input,
                      readOnly: sending,
                      minLines: 1,
                      maxLines: 4,
                      keyboardType: TextInputType.multiline,
                      decoration: const InputDecoration(
                        hintText: 'Andika ujumbe…',
                      ),
                    ),
                  ),
                  const SizedBox(width: 6),
                  IconButton.filled(
                    tooltip: 'Tuma',
                    onPressed: sending ? null : send,
                    icon: const Icon(Icons.send_rounded),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class Checkout extends StatefulWidget {
  const Checkout(this.item, {super.key});
  final Data item;
  @override
  State<Checkout> createState() => _CheckoutState();
}

class _CheckoutState extends State<Checkout> {
  late int qty = widget.item['minimum'];
  final name = TextEditingController(),
      phone = TextEditingController(),
      place = TextEditingController();
  bool delivery = false, busy = false;
  @override
  void initState() {
    super.initState();
    final user = context.store.user;
    name.text = person(user);
    phone.text = user?['phone'] ?? '';
    place.text = widget.item['meeting'];
  }

  @override
  void dispose() {
    name.dispose();
    phone.dispose();
    place.dispose();
    super.dispose();
  }

  Future<void> order() async {
    if (busy) return;
    final market = context.store, p = widget.item;
    if (name.text.trim().isEmpty ||
        phone.text.trim().isEmpty ||
        place.text.trim().isEmpty) {
      context.info('Weka jina, namba ya simu na eneo.');
      return;
    }
    setState(() => busy = true);
    try {
      final data = await market.request(
        'checkout/',
        form: {
          'item': p['id'],
          'quantity': qty,
          'price': p['price'],
          'method': delivery ? 'delivery' : 'pickup',
          'place': place.text.trim(),
          'name': name.text.trim(),
          'phone': phone.text.trim(),
        },
      );
      market.refresh();
      if (mounted) {
        context.info("Oda ${data['number']} imewekwa. Lipa ukipokea.");
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) context.info(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.item;
    return Scaffold(
      appBar: AppBar(title: const Text('Agiza bidhaa')),
      body: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          block(
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(p['title'], style: strong),
                Text(p['shop'], style: note),
                Wrap(
                  spacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      money(p['price'] * qty),
                      style: strong.copyWith(color: jade, fontSize: 19),
                    ),
                    Quantity(
                      qty,
                      p['minimum'],
                      p['stock'],
                      (v) => setState(() => qty = v),
                    ),
                  ],
                ),
              ],
            ),
          ),
          gap,
          const Text('Utapokeaje?', style: strong),
          Wrap(
            spacing: 8,
            children: [
              for (final option in [false, true])
                ChoiceChip(
                  selected: delivery == option,
                  label: Text(option ? 'Niletewe' : 'Nitaichukua'),
                  onSelected: (_) {
                    if (delivery != option) {
                      setState(() {
                        delivery = option;
                        place.text = delivery ? '' : p['meeting'];
                      });
                    }
                  },
                ),
            ],
          ),
          gap,
          field(place, delivery ? 'Anwani ya kupokea' : 'Sehemu ya kukutana'),
          gap,
          field(name, 'Jina lako'),
          gap,
          field(phone, 'Namba ya simu', type: TextInputType.phone),
          gap,
          const Text(
            'Lipa taslimu ukipokea bidhaa. Kubaliana na muuzaji kuhusu usafiri kabla ya kuagiza.',
            style: note,
          ),
        ],
      ),
      bottomNavigationBar: bottom(
        SizedBox(
          width: double.infinity,
          child: FilledButton(
            onPressed: busy ? null : order,
            child: Text(
              busy ? 'Subiri…' : 'Weka oda · ${money(p['price'] * qty)}',
            ),
          ),
        ),
      ),
    );
  }
}

class Orders extends StatefulWidget {
  const Orders({super.key, this.seller = false});
  final bool seller;
  @override
  State<Orders> createState() => _OrdersState();
}

class _OrdersState extends State<Orders> {
  final orders = <Data>[];
  int? next = 1;
  bool loading = false, changing = false;
  String? error;
  static const labels = {
    'pending': 'Inasubiri',
    'confirmed': 'Imethibitishwa',
    'ready_for_pickup': 'Tayari kuchukuliwa',
    'shipped': 'Njiani',
    'completed': 'Imekamilika',
    'cancelled': 'Imefutwa',
    'processing': 'Inaandaliwa',
  };
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load({bool reset = false}) async {
    if (loading) return;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final data = await context.store.request(
        "${widget.seller ? 'orders/seller/' : 'orders/'}?page=${reset ? 1 : next}",
      );
      if (mounted) {
        setState(() {
          if (reset) orders.clear();
          orders.addAll(rows(data['results']));
          next = data['next'];
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> change(Data o, String action) async {
    if (changing || loading) return;
    if (action == 'cash_received' ||
        action == 'cancel' ||
        action == 'decline') {
      final cash = action == 'cash_received';
      final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(
            cash
                ? 'Umepokea ${money(o['total'])} taslimu?'
                : 'Unataka kufuta oda hii?',
          ),
          content: Text(o['number']),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Rudi'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: Text(cash ? 'Nimepokea pesa' : 'Futa oda'),
            ),
          ],
        ),
      );
      if (ok != true || !mounted) return;
    }
    setState(() => changing = true);
    try {
      final market = context.store;
      await market.request(
        action == 'cancel' ? "orders/${o['id']}/cancel/" : "orders/${o['id']}/",
        form: {'action': action},
      );
      market.refresh();
      if (mounted) await load(reset: true);
    } catch (e) {
      if (mounted) context.info(e);
    } finally {
      if (mounted) setState(() => changing = false);
    }
  }

  Widget card(Data o) {
    final items = rows(o['items']);
    final seller = widget.seller;
    final status = seller && items.isNotEmpty
        ? items.first['status']
        : o['status'];
    final active = !o['paid'] && o['status'] != 'cancelled';
    final partners = <int, String>{
      if (seller)
        o['buyer']: o['name']
      else
        for (final item in items) item['seller']: item['shop'],
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: block(
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text("${o['number']}  ·  ${shortTime(o['time'])}", style: note),
            for (final item in items)
              Text("${item['qty']} × ${item['title']}", style: strong),
            Text(
              "${money(o['total'])}  ·  ${labels[status] ?? status}",
              style: strong.copyWith(color: jade),
            ),
            Text("${o['delivery'] ? 'Peleka' : 'Chukua'} · ${o['place']}"),
            if (active) const Text('Malipo taslimu ukipokea', style: note),
            Wrap(
              spacing: 5,
              children: [
                for (final partner in partners.entries)
                  TextButton.icon(
                    onPressed: () => context.push(
                      Thread(
                        partner.key,
                        partner.value,
                        draft: "Habari, naulizia oda ${o['number']}.",
                      ),
                    ),
                    icon: const Icon(Icons.chat_bubble_outline, size: 16),
                    label: Text(partner.value),
                  ),
                if (seller && o['phone'] != '')
                  IconButton(
                    tooltip: 'Piga simu',
                    onPressed: () => context.launch("tel:+${o['phone']}"),
                    icon: const Icon(Icons.call_outlined),
                  ),
                if (o['cancellable'])
                  TextButton(
                    onPressed: () => change(o, seller ? 'decline' : 'cancel'),
                    child: const Text('Futa oda'),
                  ),
              ],
            ),
            if (seller && active)
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  if (status == 'pending')
                    OutlinedButton(
                      onPressed: () => change(o, 'confirmed'),
                      child: const Text('Thibitisha'),
                    ),
                  if (status == 'confirmed' || status == 'pending')
                    OutlinedButton(
                      onPressed: () => change(o, 'ready'),
                      child: Text(o['delivery'] ? 'Imetumwa' : 'Tayari'),
                    ),
                  FilledButton(
                    onPressed: () => change(o, 'cash_received'),
                    child: const Text('Nimepokea pesa'),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.seller ? 'Oda za wateja' : 'Oda zangu')),
    body: RefreshIndicator(
      onRefresh: () => load(reset: true),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(12),
        children: [
          for (final o in orders) card(o),
          if (loading || changing)
            const LinearProgressIndicator()
          else if (error != null)
            Empty(error!, retry: () => load(reset: true))
          else if (orders.isEmpty)
            const Empty('Bado hakuna oda.')
          else if (next != null)
            TextButton(onPressed: load, child: const Text('Onyesha zaidi')),
        ],
      ),
    ),
  );
}
