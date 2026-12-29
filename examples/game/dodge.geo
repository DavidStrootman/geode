// Dodge the falling blocks: a small game in Geode, using pygame through Python interop.
//
// Move with the left and right arrow keys. Every block that falls past you scores a
// point; a block that hits you ends the game. Press R to play again, Esc to quit.
//
// Options:
//   --frames N   stop after N frames (0, the default, runs until you quit)
//   --seed N     seed for the random blocks, so a run can be repeated
//   --fps N      frames per second (default 60; 0 runs as fast as possible)

use sys
use pygame
use random.Random
use contextlib.ExitStack
use geode.std.py.none

const WIDTH: int = 480
const HEIGHT: int = 640

const BACKGROUND: Tuple[int, int, int] = [20, 24, 32]
const PLAYER_COLOR: Tuple[int, int, int] = [80, 200, 120]
const BLOCK_COLOR: Tuple[int, int, int] = [230, 90, 70]
const TEXT_COLOR: Tuple[int, int, int] = [240, 240, 240]

// -- settings -----------------------------------------------------------------

struct SettingsError extends Exception {
    message: str
}

struct Settings {
    frames: int = 0
    seed: int = 0
    fps: int = 60
}

fn parse_int(option: str, text: str) -> int or raises SettingsError {
    try {
        return int(text)
    } catch err: ValueError {
        raise SettingsError(message=option + " needs a whole number, not " + repr(text)) from err
    }
}

fn parse_settings(args: List[str]) -> Settings or raises SettingsError {
    let settings: Settings = Settings()
    for index: int in range(0, len(args), 2) {
        let option: str = args[index]
        if index + 1 >= len(args) {
            raise SettingsError(message=option + " needs a value")
        }
        let value: int = parse_int(option, args[index + 1])
        if option == "--frames" {
            settings.frames = value
        } else if option == "--seed" {
            settings.seed = value
        } else if option == "--fps" {
            settings.fps = value
        } else {
            raise SettingsError(message="unknown option " + option)
        }
    }
    return settings
}

// -- game objects ---------------------------------------------------------------

fn clamp(value: float, low: float, high: float) -> float {
    if value < low { return low }
    if value > high { return high }
    return value
}

struct Player {
    x: float
    y: float
    width: float = 60.0
    height: float = 16.0
    speed: float = 6.0

    fn rect(self) -> pygame.Rect {
        return pygame.Rect(int(self.x), int(self.y), int(self.width), int(self.height))
    }

    fn move(self, direction: float) -> Nothing {
        self.x = clamp(self.x + direction * self.speed, 0.0, WIDTH - self.width)
        return
    }
}

struct Block {
    x: float
    y: float
    size: float
    speed: float

    fn rect(self) -> pygame.Rect {
        return pygame.Rect(int(self.x), int(self.y), int(self.size), int(self.size))
    }
}

struct Game {
    player: Player
    rng: Random
    blocks: List[Block] = []
    score: int = 0
    frame: int = 0
    over: bool = False
    running: bool = True
}

fn new_player() -> Player {
    return Player(x=(WIDTH - 60) / 2, y=HEIGHT - 40)
}

// -- rules ----------------------------------------------------------------------

fn spawn(game: Game) -> Nothing {
    let size: float = game.rng.uniform(20.0, 50.0)
    let speed: float = 2.0 + game.score * 0.15 + game.rng.uniform(0.0, 2.0)
    let x: float = game.rng.uniform(0.0, WIDTH - size)
    game.blocks.append(Block(x=x, y=-size, size=size, speed=speed))
    return
}

fn restart(game: Game) -> Nothing {
    game.player = new_player()
    game.blocks = []
    game.score = 0
    game.over = False
    return
}

fn update(game: Game, left: bool, right: bool) -> Nothing {
    let direction: float = 0.0
    if left { direction -= 1.0 }
    if right { direction += 1.0 }
    game.player.move(direction)
    if game.frame % 30 == 0 { spawn(game) }
    let player: pygame.Rect = game.player.rect()
    let falling: List[Block] = []
    for block: Block in game.blocks {
        block.y += block.speed
        if block.rect().colliderect(player) {
            game.over = True
        } else if block.y > HEIGHT {
            game.score += 1
        } else {
            falling.append(block)
        }
    }
    game.blocks = falling
    return
}

fn handle_key(game: Game, key: int) -> Nothing {
    match key {
        pygame.K_ESCAPE => { game.running = False }
        pygame.K_r => { if game.over { restart(game) } }
        _ => { }
    }
    return
}

fn handle_events(game: Game) -> Nothing {
    // Dotted names in patterns are values, compared with `==` (D14.5).
    for event: pygame.event.Event in pygame.event.get() {
        match event.type {
            pygame.QUIT => { game.running = False }
            pygame.KEYDOWN => { handle_key(game, event.key) }
            _ => { }
        }
    }
    return
}

// -- drawing --------------------------------------------------------------------

fn draw(screen: pygame.Surface, font: pygame.font.Font, game: Game) -> Nothing {
    screen.fill(BACKGROUND)
    pygame.draw.rect(screen, PLAYER_COLOR, game.player.rect())
    for block: Block in game.blocks {
        pygame.draw.rect(screen, BLOCK_COLOR, block.rect())
    }
    screen.blit(font.render("Score: " + str(game.score), True, TEXT_COLOR), [10, 10])
    if game.over {
        let message: pygame.Surface = font.render("Game over: R to restart, Esc to quit", True, TEXT_COLOR)
        screen.blit(message, [(WIDTH - message.get_width()) / 2, HEIGHT / 2])
    }
    pygame.display.flip()
    return
}

// -- main loop ------------------------------------------------------------------

fn run(settings: Settings) -> int {
    // pygame has no context manager of its own, so `pygame.quit` goes on an ExitStack (D16.17).
    with stack: ExitStack = ExitStack() {
        pygame.init()
        stack.callback(pygame.quit)
        let screen: pygame.Surface = pygame.display.set_mode([WIDTH, HEIGHT])
        pygame.display.set_caption("Dodge")
        // `none` passes Python's `None`, here for pygame's default font (D12.20).
        let font: pygame.font.Font = pygame.font.Font(none, 28)
        let clock: pygame.time.Clock = pygame.time.Clock()
        let game: Game = Game(player=new_player(), rng=Random(settings.seed))
        loop {
            handle_events(game)
            if not game.running { break }
            if not game.over {
                let keys: pygame.key.ScancodeWrapper = pygame.key.get_pressed()
                update(game, keys[pygame.K_LEFT], keys[pygame.K_RIGHT])
            }
            draw(screen, font, game)
            clock.tick(settings.fps)
            game.frame += 1
            if settings.frames > 0 and game.frame >= settings.frames { break }
        }
        return game.score
    }
}

try {
    let score: int = run(parse_settings(sys.argv[1:]))
    print("final score: " + str(score))
} catch err: SettingsError {
    print("error: " + err.message)
    sys.exit(2)
}
