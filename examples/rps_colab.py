"""Rock-Paper-Scissors 1v1 example using gsclient.GameClient for Google Sheets backend.

Usage (Colab - open two notebooks):
1. Upload your service_account.json to the Colab file system or mount Drive.
2. Set SHEET_ID, ROOM, SECRET, PLAYER in each notebook differently for PLAYER.
3. Run this script cell-by-cell. Each client posts moves and polls for opponent's move.

Google Sheet requirements:
- Create a sheet with a tab named 'moves' (or let the client auto-create header on first append).

Game flow:
- Each player chooses simultaneously (rock/paper/scissors).
- A round is determined when both players have submitted the same round index.
- Moves are appended with type: {"type": "choose", "round": <int>, "choice": "rock|paper|scissors"}
- Result rows are appended by whoever detects completion first: {"type": "result", "round": <int>, "p1": <choice>, "p2": <choice>, "winner": <player or draw>}.

This is a simple demonstration; no commit-reveal is used (so theoretically one player could wait to see the other's move). For fair play, you could extend with HMAC commit + later reveal.
"""

import json
import time
from typing import Dict, Optional
from gsclient import GameClient

CHOICES = ["rock", "paper", "scissors"]
WIN_MAP = {
    ("rock", "scissors"): 1,
    ("scissors", "paper"): 1,
    ("paper", "rock"): 1,
}

class RPSGame:
    def __init__(self, client: GameClient, player: str, opponent: str):
        self.client = client
        self.player = player
        self.opponent = opponent
        self.current_round = 1
        self.my_choices: Dict[int, str] = {}
        self.opp_choices: Dict[int, str] = {}
        self.results: Dict[int, Dict] = {}

    def submit_choice(self, choice: str):
        if choice not in CHOICES:
            raise ValueError(f"Invalid choice: {choice}")
        if self.my_choices.get(self.current_round):
            print("Already submitted this round.")
            return
        move = {"type": "choose", "round": self.current_round, "player": self.player, "choice": choice}
        seq = self.client.post_move(player=self.player, move=move)
        self.my_choices[self.current_round] = choice
        print(f"Submitted choice '{choice}' for round {self.current_round} (seq={seq}).")
        self.try_resolve_round()

    def on_move(self, move: Dict):
        mtype = move.get("type")
        if mtype == "choose":
            rnd_raw = move.get("round")
            if rnd_raw is None:
                return
            try:
                rnd = int(rnd_raw)
            except (TypeError, ValueError):
                return
            ply = move.get("player")
            ch = move.get("choice") or ""
            if ply == self.opponent:
                self.opp_choices[rnd] = str(ch)
                print(f"Opponent chose for round {rnd} : {ch}")
                if rnd == self.current_round:
                    self.try_resolve_round()
        elif mtype == "result":
            rnd_raw = move.get("round")
            if rnd_raw is None:
                return
            try:
                rnd = int(rnd_raw)
            except (TypeError, ValueError):
                return
            self.results[rnd] = move
            if rnd == self.current_round:
                self.display_result(move)
                self.current_round += 1

    def try_resolve_round(self):
        # Both choices exist and no result yet
        my_ch = self.my_choices.get(self.current_round)
        opp_ch = self.opp_choices.get(self.current_round)
        if not my_ch or not opp_ch:
            return
        if self.results.get(self.current_round):
            return

        # Compute winner
        winner: Optional[str]
        if my_ch == opp_ch:
            winner = "draw"
        else:
            winner = self.player if (my_ch, opp_ch) in WIN_MAP else self.opponent

        result_move = {
            "type": "result",
            "round": self.current_round,
            "p1": self.my_choices[self.current_round],
            "p2": self.opp_choices[self.current_round],
            "winner": winner,
        }
        try:
            seq = self.client.post_move(player=self.player, move=result_move)
            print(f"Posted result for round {self.current_round} (seq={seq}) winner={winner}")
        except Exception as e:
            print(f"Failed to post result (maybe opponent posted first): {e}")

    def display_result(self, move: Dict):
        print(
            f"Round {move['round']} result: {move['p1']} vs {move['p2']} => winner: {move['winner']}"
        )


def main():
    # --- CONFIG (Colab user edits here) ---
    SHEET_ID = "YOUR_SHEET_ID"  # paste actual sheet id
    CREDS_PATH = "service_account.json"  # upload the file or mount path
    ROOM = "rps_room_1"
    SECRET = "shared_secret_key"  # all players must match
    PLAYER = "PlayerA"            # change to PlayerB in other notebook
    OPPONENT = "PlayerB"          # invert roles in other notebook
    MOVES_RANGE = "moves!A:G"

    client = GameClient(
        sheet_id=SHEET_ID,
        credentials_path=CREDS_PATH,
        room=ROOM,
        secret=SECRET,
        moves_range=MOVES_RANGE,
        poll_interval=1.0,
        read_tail=200,
    )

    game = RPSGame(client, PLAYER, OPPONENT)

    # Start polling in background
    client.start_polling(on_move=game.on_move)

    # Simple CLI loop (works in Colab cell) - run repeatedly or adapt to widgets
    try:
        while True:
            cmd = input(f"Round {game.current_round} - enter choice (rock/paper/scissors) or 'quit': ").strip()
            if cmd == "quit":
                break
            if cmd in CHOICES:
                game.submit_choice(cmd)
            else:
                print("Invalid input.")
            time.sleep(0.5)
    finally:
        client.stop_polling()
        print("Stopped polling.")

if __name__ == "__main__":
    main()
