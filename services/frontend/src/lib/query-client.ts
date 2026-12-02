import { MutationCache, QueryClient, type Query } from "@tanstack/react-query";
import axios from "axios";
import { todoKeys } from "../api/todo";

/**
 * A first load the server could not answer: no response at all, or a 5xx.
 *
 * Such a query throws to the PageErrorBoundary around the page, which says
 * the page could not load and offers Try again. Without that the page shows
 * its "nothing here yet" text, as if the data were gone. A 4xx is an answer
 * the page handles itself, and a refetch that fails keeps its data on screen.
 */
export const isPageLoadFailure = (error: unknown, query: Query): boolean =>
  query.state.data === undefined &&
  axios.isAxiosError(error) &&
  !axios.isCancel(error) &&
  (!error.response || error.response.status >= 500);

/**
 * TanStack Query client configuration.
 *
 * Any change that succeeds refreshes the To do list in the top bar: fixing
 * something anywhere in the app makes its line leave, without every page
 * having to remember the To do query.
 */
export const queryClient: QueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes
      refetchOnWindowFocus: false,
      retry: 1,
      throwOnError: isPageLoadFailure,
    },
  },
  mutationCache: new MutationCache({
    onSuccess: () => queryClient.invalidateQueries({ queryKey: todoKeys.all }),
  }),
});
