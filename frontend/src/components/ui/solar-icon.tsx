"use client";

import { Icon } from "@iconify/react/offline";
import addCircle from "@iconify-icons/solar/add-circle-bold-duotone";
import alarm from "@iconify-icons/solar/alarm-bold-duotone";
import altArrowDown from "@iconify-icons/solar/alt-arrow-down-bold-duotone";
import archive from "@iconify-icons/solar/archive-bold-duotone";
import arrowRight from "@iconify-icons/solar/arrow-right-bold-duotone";
import arrowRightDown from "@iconify-icons/solar/arrow-right-down-bold-duotone";
import arrowRightUp from "@iconify-icons/solar/arrow-right-up-bold-duotone";
import arrowUp from "@iconify-icons/solar/arrow-up-bold-duotone";
import billCross from "@iconify-icons/solar/bill-cross-bold-duotone";
import billList from "@iconify-icons/solar/bill-list-bold-duotone";
import box from "@iconify-icons/solar/box-bold-duotone";
import buildings2 from "@iconify-icons/solar/buildings-2-bold-duotone";
import calendar from "@iconify-icons/solar/calendar-bold-duotone";
import card from "@iconify-icons/solar/card-bold-duotone";
import chartSquare from "@iconify-icons/solar/chart-square-bold-duotone";
import chatRoundDots from "@iconify-icons/solar/chat-round-dots-bold-duotone";
import checkCircle from "@iconify-icons/solar/check-circle-bold-duotone";
import clockCircle from "@iconify-icons/solar/clock-circle-bold-duotone";
import closeCircle from "@iconify-icons/solar/close-circle-bold-duotone";
import dangerTriangle from "@iconify-icons/solar/danger-triangle-bold-duotone";
import database from "@iconify-icons/solar/database-bold-duotone";
import download from "@iconify-icons/solar/download-bold-duotone";
import eye from "@iconify-icons/solar/eye-bold-duotone";
import eyeClosed from "@iconify-icons/solar/eye-closed-bold-duotone";
import garage from "@iconify-icons/solar/garage-bold-duotone";
import graphUp from "@iconify-icons/solar/graph-up-bold-duotone";
import hamburgerMenu from "@iconify-icons/solar/hamburger-menu-bold-duotone";
import headphonesRound from "@iconify-icons/solar/headphones-round-bold-duotone";
import letter from "@iconify-icons/solar/letter-bold-duotone";
import lockKeyhole from "@iconify-icons/solar/lock-keyhole-bold-duotone";
import logout2 from "@iconify-icons/solar/logout-2-bold-duotone";
import play from "@iconify-icons/solar/play-bold-duotone";
import refresh from "@iconify-icons/solar/refresh-bold-duotone";
import shieldCheck from "@iconify-icons/solar/shield-check-bold-duotone";
import stars from "@iconify-icons/solar/stars-bold-duotone";
import settings from "@iconify-icons/solar/settings-bold-duotone";
import magnifer from "@iconify-icons/solar/magnifer-bold-duotone";
import testTube from "@iconify-icons/solar/test-tube-bold-duotone";
import usersGroupRounded from "@iconify-icons/solar/users-group-rounded-bold-duotone";
import usersGroupTwoRounded from "@iconify-icons/solar/users-group-two-rounded-bold-duotone";
import wallet from "@iconify-icons/solar/wallet-bold-duotone";
import walletMoney from "@iconify-icons/solar/wallet-money-bold-duotone";

const icons = {
  "add-circle": addCircle,
  "alarm": alarm,
  "alt-arrow-down": altArrowDown,
  "archive": archive,
  "arrow-right": arrowRight,
  "arrow-right-down": arrowRightDown,
  "arrow-right-up": arrowRightUp,
  "arrow-up": arrowUp,
  "bill-cross": billCross,
  "bill-list": billList,
  "box": box,
  "buildings-2": buildings2,
  "calendar": calendar,
  "card": card,
  "chart-square": chartSquare,
  "chat-round-dots": chatRoundDots,
  "check-circle": checkCircle,
  "clock-circle": clockCircle,
  "close-circle": closeCircle,
  "danger-triangle": dangerTriangle,
  "database": database,
  "download": download,
  "eye": eye,
  "eye-closed": eyeClosed,
  "garage": garage,
  "graph-up": graphUp,
  "hamburger-menu": hamburgerMenu,
  "headphones-round": headphonesRound,
  "letter": letter,
  "lock-keyhole": lockKeyhole,
  "logout-2": logout2,
  "play": play,
  "magnifer": magnifer,
  "refresh": refresh,
  "shield-check": shieldCheck,
  "settings": settings,
  "stars": stars,
  "test-tube": testTube,
  "users-group-rounded": usersGroupRounded,
  "users-group-two-rounded": usersGroupTwoRounded,
  "wallet": wallet,
  "wallet-money": walletMoney,
};

export type SolarIconName = keyof typeof icons;

export function SolarIcon({ name, size = 20, className }: { name: SolarIconName; size?: number; className?: string }) {
  return <Icon icon={icons[name]} ssr width={size} height={size} className={className}
    data-icon={`solar:${name}-bold-duotone`} aria-hidden="true" focusable="false" />;
}
