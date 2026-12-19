# Covering arrays

`arrays/CA_N_t_k_v.txt` holds N runs, k columns and v symbols; every t columns show all v^t tuples. The two `HOW` files give the constructions and programs that rebuild the files exactly.

Submitted to the public table at https://coveringarraytools.org: [pull request 300](https://github.com/chrispbsmolen/ca-tools/pull/300) (eleven arrays) and [pull request 314](https://github.com/chrispbsmolen/ca-tools/pull/314) (three arrays), both merged on 2026-12-19. The table changes often. Piyush Kumar has since extended the additive-map construction to CA(184; 3, 64, 4) and CA(304; 3, 256, 4), which replaces our 204 rows for 64 columns. CA(264; 3, 128, 4) is replaced by our CA(260; 3, 128, 4).

**Who found what.** The agent (A.M.Y with a DeepSeek model) found the restriction to linear maps through CA(120; 3, 15, 4), and later CA(55; 3, 18, 3) and CA(112; 3, 17, 4). The general form and the other arrays were worked out with Claude (Anthropic). In three repeated runs with the same task and no hint, the agent did not find the linear-map idea again.
